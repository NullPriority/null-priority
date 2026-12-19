from __future__ import annotations

"""Prefer automatic payments that preserve a legal response from the payer's hand."""

from dataclasses import dataclass, replace
from functools import lru_cache

from .additional_cost_vocabulary import ZONE_CHANGE_COST_KIND
from .mana import ManaPlanError, auto_plan_payment
from .util import normalize_mana_bundle


def selected_zone_cost_refs(option):
    refs = set()
    for selection in option.get("selected_additional_costs", ()):
        if selection.get("kind") == ZONE_CHANGE_COST_KIND:
            refs.update(selection.get("cards", ()))
            if "card" in selection:
                refs.add(selection["card"])
    return frozenset(refs)


@dataclass(frozen=True, slots=True)
class ExtortFollowupSpec:
    source_object_id: str
    source_ref: str
    source_name: str


def extort_followup_specs(host, seat) -> tuple[ExtortFollowupSpec, ...]:
    """Identify battlefield permanents with Extort (CR 702.101a) without pre-paying triggers."""
    from .rules.extort import EXTORT_CAPABILITY

    state = host.state
    registry = getattr(host, "semantics", None)
    if registry is None:
        return ()
    player = state.players.get(seat)
    if player is None:
        return ()
    extort_oracles = {
        program.oracle_id
        for program in registry.programs()
        if EXTORT_CAPABILITY in program.capability_dependencies
    }
    specs: list[ExtortFollowupSpec] = []
    for object_id in player.zones.get("battlefield", ()):
        card = state.cards.get(object_id)
        if card is None or card.phased_out or card.face_down:
            continue
        is_extort = card.oracle_id in extort_oracles
        if not is_extort:
            record = host.card_record(card)
            if record is not None and any(str(kw).lower() == "extort" for kw in getattr(record, "keywords", ())):
                is_extort = True
        if is_extort:
            specs.append(ExtortFollowupSpec(card.object_id, card.ref, host.display_name(object_id)))
    return tuple(specs)


def build_solver_followups(host, seat, excluded=(), unavailable_for_reply=()) -> tuple[dict, ...]:
    """Build disjunctive FollowupDemand specs for Extort + hand instants/flash spells."""
    followups: list[dict] = []
    extorts = extort_followup_specs(host, seat)
    if extorts:
        followups.append({
            "weight": 10 * len(extorts),
            "options": [
                {"fixed": (1, 0, 0, 0, 0, 0), "generic": 0, "reserve": (0, 0, 0, 0, 0, 0)},
                {"fixed": (0, 0, 1, 0, 0, 0), "generic": 0, "reserve": (0, 0, 0, 0, 0, 0)},
            ],
        })
    seen_prices = set()
    response_options = []
    for card in _response_candidates(host, seat, excluded or (), unavailable_for_reply or ()):
        for reqs in _response_prices(host, seat, card):
            key = tuple(sorted(reqs.items()))
            if key in seen_prices:
                continue
            seen_prices.add(key)
            fixed = tuple(int(reqs.get(c, 0)) for c in "WUBRGC")
            generic = int(reqs.get("GENERIC", 0))
            response_options.append({"fixed": fixed, "generic": generic, "reserve": (0, 0, 0, 0, 0, 0)})
    if response_options:
        followups.append({"weight": 8, "options": response_options})
    return tuple(followups)


def _planned_payment(requirements, sources, **options):
    try:
        return auto_plan_payment(requirements, sources, **options)
    except ManaPlanError:
        return None


def _locked_sources(plan):
    return frozenset(step["source_ref"] for step in plan.activations)


def _complexity(plan):
    effects = [effect for step in plan.activations for effect in step["side_effects"]]
    life = sum(effect["amount"] for effect in effects if effect["op"] in {"damage_self", "pay_life"})
    return len(plan.activations), life, len(effects)


def _future_sources(sources):
    # Independent, unrestricted taps can still be used after this payment.
    # Input-dependent and consumable modes participate in paying the current
    # spell as usual, but aren't relied on as proof of available response mana.
    result = []
    for source in sources:
        modes = tuple(mode for mode in source.modes if mode.tap_source and mode.base_fundable
                      and not (mode.price or mode.restriction or mode.conditional or mode.requires_choice
                               or mode.intermediate_only or mode.triggered_mana or mode.tap_mana_multipliers
                               or mode.double_unspent or mode.devotion_color)
                      and all(effect["op"] in {"damage_self", "pay_life"} for effect in mode.side_effects))
        if modes:
            result.append(replace(source, modes=modes))
    return tuple(result)


def _after_payment(start, plan, *, safe_refs):
    balance = dict(start)
    for step in plan.activations:
        payment = step.get("input", {}).get("payment", {})
        for color in balance:
            balance[color] -= payment.get(color, 0)
            if step["source_ref"] in safe_refs and not step["restriction"] and not step.get("input"):
                balance[color] += step["bundle"].get(color, 0)
    return {color: max(0, amount - plan.payment[color] - plan.snow_payment[color])
            for color, amount in balance.items()}


def _response_candidates(host, seat, excluded, unavailable_for_reply):
    for object_id in host.state.players[seat].zones["hand"]:
        if object_id in excluded:
            continue
        card = host.state.cards[object_id]
        if card.ref in unavailable_for_reply:
            continue
        record = host.card_record(card)
        if record is None:
            continue
        instant = "Instant" in record.type_line.partition("—")[0].split()
        if not instant and "Flash" not in record.keywords:
            continue
        yield card


def _response_prices(host, seat, card):
    from .rules.casting.proposal import build_cast_offer

    for choice in build_cast_offer(host, seat, card).cost_options:
        option = choice.to_dict()
        requirements = option["requirements"]
        if not option.get("snow") and any(requirements.values()):
            yield requirements


def preserve_response_mana(host, seat, baseline, excluded, unavailable_for_reply, discover, replan):
    """Try an equivalent current payment that keeps an instant payable."""
    candidates = tuple(_response_candidates(host, seat, excluded, unavailable_for_reply))
    if not candidates:
        return baseline
    sources = discover()
    original_modes = {source.ref: source.modes for source in sources}
    future = _future_sources(source for source in sources if source.ref not in unavailable_for_reply)
    safe_refs = frozenset(source.ref for source in future if source.modes == original_modes[source.ref])
    starting = host._spendable_mana_pool(seat, None)
    if not future and not any(starting.values()):
        return baseline
    balance = _after_payment(starting, baseline, safe_refs=safe_refs)
    tapped = _locked_sources(baseline)
    remaining = tuple(source for source in future if source.ref not in tapped)
    limit = _complexity(baseline)
    life = host.state.players[seat].life
    attempts = 0

    @lru_cache(maxsize=None)
    def reserve_sources(held, reserve_units):
        available = tuple(source for source in sources if source.ref not in held)
        try:
            return replan(available, dict(reserve_units))
        except ManaPlanError:
            return None

    prices = {}
    for card in candidates:
        for requirements in _response_prices(host, seat, card):
            price = tuple(sorted(requirements.items()))
            prices[price] = requirements

    for requirements in prices.values():
        open_reply = _planned_payment(requirements, remaining, starting_pool=balance, prefer_lower_life_cost=True)
        if open_reply is not None and _complexity(open_reply)[1] + limit[1] < life:
            return baseline

    for requirements in prices.values():
        reply = _planned_payment(requirements, future, starting_pool=starting, prefer_lower_life_cost=True)
        if reply is None:
            continue
        # Try the minimum response plan and, if a saved source is also needed
        # for the present cost, try one alternative for each such source.
        alternatives = (reply, *(
            _planned_payment(requirements, tuple(source for source in future if source.ref != ref),
                             starting_pool=starting, prefer_lower_life_cost=True)
            for ref in sorted(_locked_sources(reply))
        ))
        for kept in alternatives:
            if kept is None:
                continue
            attempts += 1
            if attempts > 8:
                return baseline
            held = _locked_sources(kept)
            produced = normalize_mana_bundle(None)
            for step in kept.activations:
                for color, amount in step["bundle"].items():
                    produced[color] += amount
            reserve = tuple((color, count - produced[color]) for color, count in kept.payment.items()
                            if count > produced[color])
            payment = reserve_sources(held, reserve)
            if payment is None:
                continue
            score = _complexity(payment)
            if any(new > old for new, old in zip(score, limit, strict=True)):
                continue
            untouched = tuple(source for source in future if source.ref in held)
            leftovers = _after_payment(starting, payment, safe_refs=safe_refs)
            verified_reply = _planned_payment(
                requirements, untouched, starting_pool=leftovers, prefer_lower_life_cost=True,
            )
            if verified_reply is not None and score[1] + _complexity(verified_reply)[1] < life:
                return payment
    return baseline
