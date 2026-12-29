"""Announced-X affordability through normal cast price owners."""

from __future__ import annotations

from collections.abc import Collection
import copy
from typing import Any, Mapping, Sequence, TYPE_CHECKING
from ...printed_mana_cost_model import cast_snow_payment_kwargs
from .colored_hand_credit import HAND_CREDIT_AMOUNT

if TYPE_CHECKING:
    from .costs import CastCostHost


_POOL_COVERS_DEMAND = object()


def _plain_convoke_capacity(sources, pool, candidates):
    """Bound payment units by counting each physical permanent only once."""
    from ...convoke import ConvokeCandidate
    from ...mana import MANA_COLORS, ManaSource
    from ...mana_planning import _fixed_mana_fields

    if (type(sources) is not tuple or type(candidates) is not tuple
            or type(pool) is not dict or set(pool) != set(MANA_COLORS)
            or any(type(key) is not str or type(value) is not int or value < 0 for key, value in pool.items())):
        return None
    if (any(type(candidate) is not ConvokeCandidate for candidate in candidates)
            or any(len({getattr(candidate, key) for candidate in candidates}) != len(candidates)
                   for key in ("ref", "object_id", "logical_object_id"))):
        return None
    if any(type(source) is not ManaSource or type(source.object_id) is not str or not source.object_id
           or type(source.modes) is not tuple or not source.modes for source in sources):
        return None
    if _fixed_mana_fields((source, source.modes) for source in sources) is None:
        return None
    units = {}
    for source in sources:
        if source.object_id in units:
            return None
        for mode in source.modes:
            if (mode.tap_source is not True or mode.price is not None or mode.land_mana_replacement_providers
                    or any(type(color) is not str or color not in MANA_COLORS or type(amount) is not int or amount < 0
                           for color, amount in mode.bundle.items())):
                return None
        units[source.object_id] = max(mode.total for mode in source.modes)
    # Convoke excludes this object from every remaining mana payment.
    for candidate in candidates:
        units[candidate.object_id] = max(1, units.get(candidate.object_id, 0))
    return sum(pool.values()) + sum(units.values())


def _convoke_capacity(host, seat, spend_context, *, demand=None):
    from ...cost_payments import _uses_stock_fixed_mana_quote, current_mana_spending_policy, mana_provenance_lots
    from .costs import _convoke_candidates
    from .source_placement import _CONVOKE_CAPACITY_MINIMUM, _CastManaInputs

    candidates = _convoke_candidates(host, seat)
    if len(candidates) < _CONVOKE_CAPACITY_MINIMUM or not _uses_stock_fixed_mana_quote():
        return None
    inputs = getattr(host._mana_quote(seat, spend_context), "cast_inputs", None)
    if (type(inputs) is not _CastManaInputs or inputs.caster != seat or inputs.context is not spend_context
            or mana_provenance_lots(inputs.state.players[seat])
            or current_mana_spending_policy(inputs, seat, spend_context) is not None):
        return None
    pool = inputs._spendable_mana_pool(seat, spend_context)
    # A quantity bound cannot reject this price. Let the solver check
    # colors from the pool first and defer discovery until it is needed.
    if type(pool) is not dict or any(type(value) is not int or value < 0 for value in pool.values()):
        return None
    if demand is not None and sum(pool.values()) >= demand:
        return _POOL_COVERS_DEMAND
    sources = inputs.available_mana_sources(seat, spend_context=spend_context)
    return _plain_convoke_capacity(sources, pool, candidates)


def quoted_printed_x_price(host, card, option, response):
    """Keep the exact base and surcharges behind a composed X quote."""
    from ...harmonize import FINGERPRINT as HARMONIZE_FINGERPRINT
    from ...kicker import POSITIVE_GENERIC_KICKER_X
    from ...cast_lifecycles import GRANTED_ESCAPE_USE_FIELD
    from ...semantic_runtime.battlefield_blitz import GRANTED_BLITZ_FIELD
    from ...phasing_model import has_announced_phase_out_targets
    from ..announced_mana_value_target import ANNOUNCED_MANA_VALUE_LIMIT
    from ..multikicker_target_shapes import TARGET_FIELD as MULTIKICKER_TARGET_FIELD
    from .spell_text import CAST_TEXT_FRAMES

    spliced_phasing = CAST_TEXT_FRAMES in option and has_announced_phase_out_targets(option.get("effects", ()))
    kicker_x = option.get(POSITIVE_GENERIC_KICKER_X)
    granted_escape = GRANTED_ESCAPE_USE_FIELD in option
    granted_blitz = option.get(GRANTED_BLITZ_FIELD)
    variable_bestow = option.get("id") == "bestow" and bool(option.get("x_symbols"))
    if (
        kicker_x is None and not option.get(ANNOUNCED_MANA_VALUE_LIMIT)
        and option.get("id") != "miracle"
        and not variable_bestow
        and not (spliced_phasing or granted_escape or granted_blitz or HARMONIZE_FINGERPRINT in option
                 or MULTIKICKER_TARGET_FIELD in option)
    ):
        return None

    units = int(option["x_symbols"]) if variable_bestow else 1
    if spliced_phasing or granted_escape or granted_blitz:
        from ...util import parse_mana_symbols
        from .face_queries import current_printed_cast_mana_cost

        record = host.card_record(card)
        if record is None:
            return None
        units = parse_mana_symbols(current_printed_cast_mana_cost(host, card, record)).count("X")
        if not units:
            return None
    requirements = dict(option["base_requirements"])
    charged_x = (granted_blitz["priced_x"] if granted_blitz else
                 kicker_x if kicker_x is not None else response.get("x") or 0)
    if not variable_bestow or requirements.get("GENERIC", 0) >= units * charged_x:
        requirements["GENERIC"] -= units * charged_x
    price = {"requirements": requirements}
    if "snow" in option:
        price["snow"] = option["snow"]
    if granted_blitz is not None:
        price[GRANTED_BLITZ_FIELD] = granted_blitz
        from ...printed_mana_cost_model import PRINTED_PHYREXIAN_LIFE_FIELD
        if PRINTED_PHYREXIAN_LIFE_FIELD in option:
            price[PRINTED_PHYREXIAN_LIFE_FIELD] = option[PRINTED_PHYREXIAN_LIFE_FIELD]
    return price, units


def _maximum_affordable_x_with_mechanics(
    host: CastCostHost,
    seat: str,
    card: Any,
    program: Any,
    mechanics: Sequence[Mapping[str, Any]],
    *,
    spend_context: Any,
    minimum: int = 0,
    limit: int = 100,
    reserved_cards: Sequence[Any] = (),
    targeted_cost: Mapping[str, Any] | None = None,
    generic_credit: int = 0,
    reserved_credit_sources: Collection[str] = (),
    quoted_price: tuple[Mapping[str, Any], int] | None = None,
) -> int:
    from ...mana import valid_payment_requirements
    from ...semantic_runtime.cast_costs import active_spell_mana_floor
    from .costs import _apply_payment_mechanics, _finish_mana_total
    from .source_placement import _CONVOKE_CAPACITY_MINIMUM, _CastAffordabilityHost, quote_cast_affordability
    from .static_modifiers import apply_cast_static_reductions

    mana_floor = active_spell_mana_floor(host)
    credit_sources = set(reserved_credit_sources)
    can_pay = quote_cast_affordability(host, seat, spend_context)
    payment_host = host
    if any(str(mechanic.get("kind") or "").casefold() == "convoke" for mechanic in mechanics):
        quoted = getattr(can_pay, "payment_host", None)
        if type(quoted) is _CastAffordabilityHost and quoted.source is card:
            payment_host = quoted
    check_capacity = payment_host is not host and not (reserved_cards or generic_credit or credit_sources)
    capacity = None
    batch_pay = getattr(can_pay, "batch_for_plain_costs", None)
    if (batch_pay is not None and quoted_price is not None
            and set(quoted_price[0]) == {"requirements"} and not mechanics
            and targeted_cost is None and not generic_credit and not reserved_cards and not credit_sources
            and minimum < limit):
        base, units = quoted_price

        def demands(start, end):
            prices = []
            for value in range(start, end):
                requirements = host._mana_vector(base["requirements"])
                requirements["GENERIC"] += units * value
                option = {"requirements": requirements}
                apply_cast_static_reductions(host, seat, card, option, program=program)
                payments = _finish_mana_total(host, seat, option, mechanics, mana_floor)
                payment = _apply_payment_mechanics(
                    host, seat, option, payments, {}, hint=True, spend_context=spend_context,
                )
                if payment is None or payment[1]:
                    return None
                prices.append(option["requirements"])
            return prices

        maximum = -1
        for start in range(minimum, limit + 1, 4):
            prices = demands(start, min(start + 4, limit + 1))
            if prices is None:
                break
            results = batch_pay(prices)
            if results is None:
                break
            for value, payable in enumerate(results, start):
                if not payable:
                    return maximum
                maximum = value
        else:
            return maximum
    maximum = -1
    for value in range(minimum, limit + generic_credit + 1):
        if quoted_price is None:
            printed, _ = host._compiled_printed_cost_options(
                seat, card, x_value=value, hint=False,
            )
        else:
            base, units = quoted_price
            requirements = dict(base["requirements"])
            requirements["GENERIC"] += units * value
            printed = ({**base, "requirements": requirements},)
        value_payable = False
        for raw_option in printed:
            option = copy.deepcopy(raw_option)
            option["requirements"] = host._mana_vector(option["requirements"])
            if targeted_cost is not None:
                option['targeted_cost'] = targeted_cost
                from .targeted_costs import apply_target_cost_increase
                apply_target_cost_increase(option)
            if generic_credit:
                option[HAND_CREDIT_AMOUNT] = generic_credit
            apply_cast_static_reductions(
                host,
                seat,
                card,
                option,
                program=program,
            )
            payments = _finish_mana_total(host, seat, option, mechanics, mana_floor)
            # CR 601.2f-h. Only the adjusted price is comparable. A failed
            # alternative says nothing about other printed choices at this X.
            if (len(payments) == 1 and payments[0].get("kind") == "convoke" and "snow" not in option
                    and valid_payment_requirements(option["requirements"], 0)):
                demand = sum(option["requirements"].values())
                if check_capacity and demand > _CONVOKE_CAPACITY_MINIMUM:
                    bound = _convoke_capacity(payment_host, seat, spend_context, demand=demand)
                    if bound is not _POOL_COVERS_DEMAND:
                        capacity = bound
                        check_capacity = False
                if capacity is not None and demand > capacity:
                    continue
            payment = _apply_payment_mechanics(
                payment_host,
                seat,
                option,
                payments,
                {},
                hint=True,
                spend_context=spend_context,
                reserved_cards=reserved_cards,
            )
            if payment is None:
                continue
            _, selected = payment
            if can_pay(
                option["requirements"],
                exclude_sources={source.object_id for source in selected} | credit_sources,
                **cast_snow_payment_kwargs(option),
            ):
                value_payable = True
                break
        if not value_payable:
            break
        maximum = value
    return maximum
