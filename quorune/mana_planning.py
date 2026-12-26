from __future__ import annotations

"""Ordered source selection when a compiled mana mode has a mana price."""

from dataclasses import dataclass, replace
from typing import Callable

from .activation_mana_cost import ActivationManaCostOption
from .mana import MANA_COLORS, ManaMode, ManaModePrice, ManaSource
from .native_rules import native as _quorune_rules_native
from .replacement.immutable import FrozenMap
from .mana_provenance import (
    PlanningManaPool, add_mana, mana_provenance_lots, snow_mana_pool, spend_mana, spendable_mana_pool,
)
from .util import normalize_mana_bundle, pay_mana_from_pool


_FROZEN_LOOKUP = FrozenMap._lookup
_FROZEN_GETATTRIBUTE = FrozenMap.__getattribute__
_FROZEN_GETITEM = FrozenMap.__getitem__
_FROZEN_GETITEM_CODE = _FROZEN_GETITEM.__code__


def _native_frozen_mana_type():
    if (FrozenMap._lookup is _FROZEN_LOOKUP and FrozenMap.__getattribute__ is _FROZEN_GETATTRIBUTE
            and FrozenMap.__getitem__ is _FROZEN_GETITEM and _FROZEN_GETITEM.__code__ is _FROZEN_GETITEM_CODE):
        return FrozenMap
    return None


@dataclass(frozen=True, slots=True)
class ManaPlanFunding:
    pool: PlanningManaPool
    restriction_allows: Callable[[str, str | None], bool]
    spend_context: str | None
    life_budget: int | None = None
    life_payment_loss: Callable[[int], int] | None = None
    source_budget: tuple[frozenset[str], int] | None = None

    def __post_init__(self):
        if self.life_budget is not None and (type(self.life_budget) is not int or self.life_budget < 0):
            raise ValueError("A mana source life budget must be a nonnegative integer")

        if self.source_budget is not None and (
            not isinstance(self.source_budget, tuple) or len(self.source_budget) != 2
            or not isinstance(self.source_budget[0], frozenset)
            or any(type(oid) is not str or not oid for oid in self.source_budget[0])
            or type(self.source_budget[1]) is not int or not 0 <= self.source_budget[1] <= len(self.source_budget[0])
        ):
            raise ValueError("The available source count must be within the set of eligible objects")

    def life_debit(self, mode: ManaMode) -> int:
        """Account for paid life costs independently of damage-based ranking."""
        prices = [effect["amount"] for effect in mode.side_effects if effect.get("op") == "pay_life"]
        if mode.price is not None and mode.price.option.life_payment:
            prices.append(mode.price.option.life_payment)
        if self.life_payment_loss is not None:
            return sum(self.life_payment_loss(amount) for amount in prices)
        return sum(prices)


def _output_capacity(modes, *, base_allowed=lambda _mode: True):
    outputs = tuple(mode.funding_output(base_fundable=base_allowed(mode))[0] for mode in modes)
    return {color: max((output.get(color, 0) for output in outputs), default=0) for color in MANA_COLORS}


def _optimistic_pool(pool, capacities):
    result = normalize_mana_bundle(pool)
    for capacity in capacities:
        for color, amount in capacity.items():
            result[color] += amount
    return result


def _can_fund(price, pool):
    try:
        pay_mana_from_pool(pool, price.option.requirements, spending_policy=price.spending_policy)
    except ValueError:
        return False
    return True


def _exact_bundles(pool, amount, colors=MANA_COLORS):
    if not amount:
        yield {}
        return
    if not colors:
        return
    color, *rest = colors
    for count in range(min(pool[color], amount), -1, -1):
        for suffix in _exact_bundles(pool, amount - count, rest):
            yield {**suffix, **({color: count} if count else {})}


def available_mode_payments(mode, pool, allows):
    if mode.price is None:
        yield {}
        return
    price = mode.price
    available = spendable_mana_pool(pool, restriction_allows=allows, spend_context=price.spend_context)
    if (
        _quorune_rules_native.MANA_SEARCH_COLORS == MANA_COLORS
        and type(price) is ManaModePrice and price.spending_policy is None
        and type(price.option) is ActivationManaCostOption and price.option.snow_payment == 0
    ):
        requirements = price.option.requirements
        from_demand = getattr(_quorune_rules_native, "exact_mana_payments_from_demand", None)
        payments = from_demand(available, requirements, _native_frozen_mana_type()) if from_demand is not None else None
        if payments is None:
            payments = _quorune_rules_native.exact_mana_payments(
                available, tuple(requirements[color] for color in MANA_COLORS), requirements["GENERIC"],
            )
        if payments is not None:
            yield from payments
            return
    if not _can_fund(price, available):
        return
    for bundle in _exact_bundles(available, sum(price.option.requirements.values())):
        try:
            pay_mana_from_pool(available, price.option.requirements, payment=bundle, spending_policy=price.spending_policy)
        except ValueError:
            continue
        yield bundle


def _pool_after_step(pool, source, mode, payment, allows, departed):
    next_pool = PlanningManaPool.capture(pool)
    if mode.price is not None:
        spend_mana(next_pool, payment, snow_payment=None, restriction_allows=allows, spend_context=mode.price.spend_context)
    if mode.double_unspent:
        mode = replace(mode, bundle=dict(next_pool.mana_pool))
    add_mana(next_pool, mode.production_output(departed), snow=source.snow,
             restriction=mode.restriction or None, treasure=source.treasure, source_ref=source.ref)
    for output in mode.triggered_mana:
        if output.survives(departed):
            add_mana(next_pool, output.bundle.bundle, snow=output.snow,
                     treasure=output.treasure, source_ref=output.provider_ref)
    return next_pool, mode


def _ordered_mode_allowed(mode, contexts, allows, allow_conditional):
    if mode.requires_choice:
        return False
    if mode.intermediate_only:
        return any(allows(mode.restriction, context) for context in contexts)
    return allow_conditional or not mode.conditional


def _fixed_mana_fields(groups, *, budgeted=False):
    packed = []
    for source, modes in groups:
        if type(source) is not ManaSource or source.snow is not False or source.treasure is not False:
            return None
        row = []
        for mode in modes:
            if (type(mode) is not ManaMode or type(mode.bundle) is not dict
                    or (mode.side_effects != () and (
                        not budgeted or type(mode.side_effects) is not tuple
                        or any(effect.get("op") not in {"pay_life", "damage_self"} for effect in mode.side_effects)
                    ))
                    or mode.triggered_mana != () or mode.tap_mana_multipliers != ()
                    or mode.restriction or mode.conditional or mode.intermediate_only or mode.requires_choice
                    or not mode.base_fundable
                    or mode.double_unspent or mode.devotion_color is not None or mode.artifact_hand_mana is not None):
                return None
            price = mode.price
            if price is None:
                option = None
            elif (type(price) is ManaModePrice and price.spending_policy is None
                  and type(price.option) is ActivationManaCostOption
                  and not price.option.snow_payment and (budgeted or not price.option.life_payment)):
                option = price.option
            else:
                return None
            row.append((mode.bundle, option))
        packed.append(row)
    return packed


def prepare_fixed_mana_quote(sources):
    """Prepare source costs for repeated unrestricted affordability reads."""
    native = _quorune_rules_native
    prepare = getattr(native, "prepare_fixed_mana_quote", None)
    if prepare is None or native.MANA_SEARCH_COLORS != MANA_COLORS:
        return None
    if any(type(source) is not ManaSource or type(source.object_id) is not str
           or type(source.modes) is not tuple for source in sources):
        return None
    groups = _fixed_mana_fields((source, source.modes) for source in sources)
    if groups is None or not any(option is not None for group in groups for _, option in group):
        return None
    return prepare(list(zip((source.object_id for source in sources), groups, strict=True)), _native_frozen_mana_type())


def _prepare_ordered_fixed_mana(groups, pool, demand, *, life_budget=None, life_debits=None):
    native = _quorune_rules_native
    if (native.MANA_SEARCH_COLORS != MANA_COLORS
            or type(pool) is not PlanningManaPool or mana_provenance_lots(pool)):
        return None
    available = pool.mana_pool
    packed = _fixed_mana_fields(groups, budgeted=life_budget is not None)
    if packed is None:
        return None
    fixed, generic, reserve = demand
    from_fields = getattr(native, "ordered_fixed_mana_from_fields", None)
    if from_fields is not None:
        if life_budget is not None:
            return from_fields(
                packed, available, fixed, generic, reserve, _native_frozen_mana_type(),
                life_debits=life_debits, life_available=life_budget,
            )
        prepared = from_fields(packed, available, fixed, generic, reserve, _native_frozen_mana_type())
        if prepared is not None:
            return prepared
    if life_budget is not None:
        return None
    return _legacy_ordered_fixed_mana(native, packed, available, fixed, generic, reserve)


def _legacy_ordered_fixed_mana(native, groups, available, fixed, generic, reserve):
    if (type(available) is not dict or set(available) != set(MANA_COLORS)
            or any(type(color) is not str or type(amount) is not int or amount < 0
                   for color, amount in available.items())):
        return None
    packed = []
    for modes in groups:
        row = []
        for bundle, option in modes:
            if any(type(key) is not str or key not in MANA_COLORS or type(value) is not int or value < 0
                   for key, value in bundle.items()):
                return None
            payment = None
            if option is not None:
                required = option.requirements
                payment = tuple(required[color] for color in MANA_COLORS), required["GENERIC"]
            row.append({"gain": tuple(bundle.get(color, 0) for color in MANA_COLORS), "price": payment})
        packed.append(row)
    try:
        return native.ordered_fixed_mana(
            packed, tuple(available[color] for color in MANA_COLORS),
            tuple(fixed[color] for color in MANA_COLORS), generic,
            tuple(reserve[color] for color in MANA_COLORS),
        )
    except OverflowError:
        return None


def _reachable_funding_modes(groups, starting_pool):
    """Relax restrictions and quotas only to disprove unreachable price chains.

    Each source contributes at most its greatest output of each color. Start
    with unpriced effects. A filter may enable a different filter, so repeat
    until no new priced mode can be funded, even on the optimistic pool.
    """
    if not any(mode.price for _, modes in groups for mode in modes):
        return groups
    available = normalize_mana_bundle(starting_pool)
    capacities = [normalize_mana_bundle(None) for _ in groups]
    admitted = set()
    while True:
        size = len(admitted)
        for i, (_, modes) in enumerate(groups):
            for j, mode in enumerate(modes):
                if (i, j) in admitted:
                    continue
                if mode.price is not None:
                    # An alternative mode of this very source cannot pay its
                    # activation price. Keep the initial pool and other sources.
                    external = {color: n - capacities[i][color] for color, n in available.items()}
                    if not _can_fund(mode.price, external):
                        continue
                admitted.add((i, j))
                output, _ = mode.funding_output(base_fundable=True)
                for color, n in output.items():
                    if n > capacities[i][color]:
                        available[color] += n - capacities[i][color]
                        capacities[i][color] = n
        if len(admitted) == size:
            break
    candidates = ((source, tuple(m for j, m in enumerate(modes) if (i, j) in admitted))
                  for i, (source, modes) in enumerate(groups))
    return tuple((source, modes) for source, modes in candidates if modes)


def ordered_mana_selection(
    sources: tuple[ManaSource, ...],
    funding: ManaPlanFunding,
    can_pay: Callable[[dict[str, int], dict[str, int]], bool],
    *,
    allow_conditional: bool,
    unrestricted_demand=None,
    minimum_total: int = 0,
) -> tuple[list[tuple[ManaSource, ManaMode, dict[str, int]]], dict[str, int], dict[str, int]] | None:
    """Find a legal funding order, with one committed mode per source."""
    contexts = {mode.price.spend_context for source in sources for mode in source.modes if mode.price}
    triggered = any(mode.triggered_mana for source in sources for mode in source.modes)
    sacrificed_sources = {source.object_id for source in sources if any(mode.consumes_source for mode in source.modes)}
    order_matters = triggered or any(provider in sacrificed_sources for source in sources for mode in source.modes
                                    for provider, _ in mode.tap_mana_multipliers)
    order_matters = order_matters or any(provider in sacrificed_sources for source in sources for mode in source.modes
                                        for provider in mode.land_mana_replacement_providers)
    life_budget = funding.life_budget
    source_budget = funding.source_budget
    if not contexts and not order_matters and life_budget is None and source_budget is None:
        return None
    allows = funding.restriction_allows
    groups = tuple((source, tuple(mode for mode in source.modes
        if _ordered_mode_allowed(mode, contexts, allows, allow_conditional))) for source in sources)
    groups = tuple((source, modes) for source, modes in groups if modes)
    linear = not any(mode.double_unspent or mode.land_mana_replacement_providers or mode.tap_mana_multipliers
                     for _, modes in groups for mode in modes)
    if source_budget is not None and linear:
        groups = _reachable_funding_modes(groups, funding.pool.mana_pool)
    seeds = {
        context: _optimistic_pool(
            spendable_mana_pool(funding.pool, restriction_allows=allows, spend_context=context),
            (_output_capacity((mode for mode in modes if mode.price is None),
                base_allowed=lambda mode: not mode.restriction or allows(mode.restriction, context))
             for _source, modes in groups),
        )
        for context in contexts
    }
    if life_budget is None and source_budget is None and not order_matters and not any(mode.price and _can_fund(mode.price, seeds[mode.price.spend_context])
               for _source, modes in groups for mode in modes):
        return None
    life_debits = (
        tuple(tuple(funding.life_debit(mode) for mode in modes) for _, modes in groups)
        if life_budget is not None else None
    )
    # The native scalar budget is reserved for life. Never bypass a
    # simultaneous source cardinality constraint through a fixed quote.
    if unrestricted_demand is not None and source_budget is None:
        prepared = _prepare_ordered_fixed_mana(
            groups, funding.pool, unrestricted_demand, life_budget=life_budget, life_debits=life_debits,
        )
        if prepared is not None:
            payable, choices, final = prepared
            if not payable:
                return None
            steps = [
                (groups[index][0], groups[index][1][mode], {
                    color: amount for color, amount in reversed(tuple(zip(MANA_COLORS, payment, strict=True))) if amount
                })
                for index, mode, payment in choices
            ]
            return steps, dict(zip(MANA_COLORS, final, strict=True)), normalize_mana_bundle(None)
    # A source chooses only one mode. Bound the greatest net output of
    # the remaining noncandidates plus the best remaining candidate slots.
    limited, maximum = source_budget if source_budget is not None else (frozenset(), 0)
    charged = frozenset(i for i, (source, _) in enumerate(groups) if source.object_id in limited)
    net = ()
    if minimum_total and (linear or source_budget is None and not any(
            mode.double_unspent or mode.land_mana_replacement_providers for _, modes in groups for mode in modes)):
        net = tuple(max(0, max(
            sum(mode.funding_output(base_fundable=True)[0].values())
            - (sum(mode.price.option.requirements.values()) if mode.price else 0)
            for mode in modes
        )) for _, modes in groups)

    def insufficient(pool, remaining, slots):
        if not net:
            return False
        ceiling = sum(pool.mana_pool.values()) + sum(net[i] for i in remaining - charged)
        if slots:
            ceiling += sum(sorted((net[i] for i in remaining & charged), reverse=True)[:slots])
        return ceiling < minimum_total

    indexes = frozenset(range(len(groups)))
    if insufficient(funding.pool, indexes, maximum):
        return None
    capacities = tuple(_output_capacity(modes) for _source, modes in groups)
    failed = set()
    visits = 0
    visit_limit = 250_000
    max_visited = 65_536

    def visit(pool, remaining, steps, departed, remaining_life):
        nonlocal visits
        visits += 1
        if source_budget is None and visits > visit_limit:
            return None
        spendable = spendable_mana_pool(pool, restriction_allows=allows, spend_context=funding.spend_context)
        snow = snow_mana_pool(pool, restriction_allows=allows, spend_context=funding.spend_context)
        if can_pay(spendable, snow):
            return list(steps), spendable, snow
        key = (remaining, tuple(pool.mana_pool[color] for color in MANA_COLORS),
               mana_provenance_lots(pool), departed, remaining_life)
        if key in failed:
            return None
        # The remaining IDs determine spent slots, so the existing key
        # distinguishes every balance without exposing a private choice.
        slots = maximum - len(charged - remaining)
        if source_budget is not None and insufficient(pool, remaining, slots):
            return None
        eligible = remaining if slots else remaining - charged
        optimistic = _optimistic_pool(pool.mana_pool, (capacities[index] for index in eligible))
        for index in remaining:
            doubles = [mode for mode in groups[index][1] if mode.double_unspent]
            if doubles:
                from math import prod

                factor = 1 + max(prod(value for _, value in mode.tap_mana_multipliers) for mode in doubles)
                optimistic = {color: amount * factor for color, amount in optimistic.items()}
        if can_pay(optimistic, optimistic):
            for index in sorted(eligible, key=lambda i: (i in charged, i)):
                source, modes = groups[index]
                for mode_index, mode in enumerate(modes):
                    next_life = remaining_life
                    if remaining_life is not None:
                        next_life = remaining_life - life_debits[index][mode_index]
                        if next_life < 0:
                            continue
                    for payment in available_mode_payments(mode, pool, allows):
                        next_pool, resolved_mode = _pool_after_step(pool, source, mode, payment, allows, departed)
                        next_departed = departed | {source.object_id} if mode.consumes_source else departed
                        yield next_pool, remaining - {index}, (*steps, (source, resolved_mode, payment)), next_departed, next_life
        if len(failed) < max_visited:
            failed.add(key)
        return None

    # A long chain of physical token payments must not consume the Python
    # call stack. Resume the same deterministic DFS order after a failed step.
    frames = [visit(funding.pool, indexes, (), frozenset(), life_budget)]
    while frames:
        try:
            child = next(frames[-1])
        except StopIteration as done:
            if done.value is not None:
                return done.value
            frames.pop()
        else:
            frames.append(visit(*child))
    return None
