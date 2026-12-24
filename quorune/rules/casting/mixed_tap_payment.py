from __future__ import annotations

"""A shared allocation over the existing Convoke and Improvise resources."""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .costs import CastCostHost

from ...casting_payment_keywords import PAYMENT_GRANT_SCOPE_FIELD
from ...convoke import CONVOKE_PAYMENT_SYMBOLS, ConvokeCandidate, canonical_mana_requirements, find_convoke_plan
from ...printed_mana_cost_model import cast_snow_payment_kwargs


MIXED_TAP_PAYMENT_FIELD = "mixed_tap_payment"


def supports_mixed_tap_payment(mechanics):
    return len(mechanics) == 2 and {value.get("kind") for value in mechanics} == {"convoke", "improvise"} and any(
        value.get(PAYMENT_GRANT_SCOPE_FIELD) in {"battlefield", "next_spell"} for value in mechanics
    )


def _recommended_mixed_payment(host, seat, option, *, spend_context, reserved_cards):
    from .costs import _convoke_candidates, _convoke_plan_is_affordable, _improvise_candidates

    reserved = {card.object_id for card in reserved_cards}
    creatures = tuple(candidate for candidate in _convoke_candidates(host, seat) if candidate.object_id not in reserved)
    creature_ids = {candidate.object_id for candidate in creatures}
    # An artifact creature can fill either role. For advice, its Convoke
    # candidate already includes generic payment and all of its colors.
    artifacts = tuple(ConvokeCandidate(card.ref, card.object_id, card.logical_object_id)
        for card in _improvise_candidates(host, seat) if card.object_id not in reserved | creature_ids)
    plan = find_convoke_plan(option["requirements"], (*creatures, *artifacts), affordable=lambda candidate:
        _convoke_plan_is_affordable(host, seat, candidate, spend_context=spend_context,
            reserved_cards=reserved_cards, **cast_snow_payment_kwargs(option)))
    if plan is None:
        return None
    return {
        "convoke_cards": [value.candidate.ref for value in plan.contributions if value.candidate.object_id in creature_ids],
        "improvise_cards": [value.candidate.ref for value in plan.contributions if value.candidate.object_id not in creature_ids],
    }


def apply_tap_payments(host, seat, option, mechanics, response, *, hint, spend_context, selected_cards, choice_schema):
    from .costs import _apply_convoke, _apply_improvise

    if not mechanics:
        return True
    context = dict(spend_context=spend_context, selected_cards=selected_cards, choice_schema=choice_schema)
    if len(mechanics) == 1:
        mechanic = mechanics[0]
        if str(mechanic.get("kind") or "").casefold() == "convoke":
            return _apply_convoke(host, seat, option, response, hint=hint, **context)
        return _apply_improvise(host, seat, option, mechanic, response, hint=hint, **context)

    improvise = next(value for value in mechanics if value.get("kind") == "improvise")
    selections = (_recommended_mixed_payment(host, seat, option, spend_context=spend_context, reserved_cards=selected_cards)
                  if hint else response)
    if selections is None:
        return False
    original = canonical_mana_requirements(option["requirements"])
    # Publish both allocations together. Keep choice diagnostics on rejection.
    staged = dict(option)
    staged_cards = list(selected_cards)
    context["selected_cards"] = staged_cards
    if (not _apply_improvise(host, seat, staged, improvise, selections, hint=False, **context)
            or not _apply_convoke(host, seat, staged, selections, hint=False, **context)):
        return False
    option.update(staged)
    selected_cards[:] = staged_cards
    if hint:
        schema = choice_schema["convoke_cards"]
        schema["maximum"] = min(len(schema["legal_refs"]), sum(original[symbol] for symbol in CONVOKE_PAYMENT_SYMBOLS))
        option.setdefault("recommended_payment_refs", {}).update(selections)
    else:
        option[MIXED_TAP_PAYMENT_FIELD] = {"schema_version": 1, "improvise_cards": list(selections.get("improvise_cards") or [])}
    return True


def revalidate_mixed_tap_payment(host, proposal, option):
    if MIXED_TAP_PAYMENT_FIELD not in option:
        return
    from .costs import revalidate_improvise_payment, revalidate_convoke_payment

    value = option[MIXED_TAP_PAYMENT_FIELD]
    if (not isinstance(value, Mapping) or set(value) != {"schema_version", "improvise_cards"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1):
        raise ValueError("Mixed tap payment snapshot is malformed")
    refs = value["improvise_cards"]
    if not isinstance(refs, list):
        raise ValueError("Mixed Improvise selections are malformed")
    revalidate_improvise_payment(host, proposal, refs)
    plan = revalidate_convoke_payment(host, proposal.seat, option)
    if plan is None or set(refs).intersection(plan.selected_refs):
        raise ValueError("A mixed payment resource changed during mana payment")


def _find_improvise_plan(
    host: CastCostHost,
    seat: str,
    requirements: Mapping[str, int],
    candidates: Sequence[Any],
    *,
    spend_context: Any,
    reserved_cards: Sequence[Any] = (),
    maximum_taps: int | None = None,
    snow_required: int = 0,
) -> tuple[dict[str, int], list[Any]] | None:
    """Find a deterministic minimum-card Improvise payment."""

    base = host._mana_vector(requirements)
    best: tuple[dict[str, int], list[Any]] | None = None

    def search(index: int, selected: list[Any]) -> None:
        nonlocal best
        if best is not None and len(selected) >= len(best[1]):
            return
        reduced = host._mana_vector(base)
        if len(selected) > reduced["GENERIC"]:
            return
        if maximum_taps is not None and len(selected)>maximum_taps:return
        reduced["GENERIC"] -= len(selected)
        if host._cost_is_affordable(
            seat,
            reduced,
            exclude_sources={card.object_id for card in (*reserved_cards,*selected)},
            spend_context=spend_context,
            **({"snow_required": snow_required} if snow_required else {}),
        ):
            best = (reduced, list(selected))
            return
        # Visit the same skip-first subsets without quoting the unchanged
        # selection again at every skipped position.
        for position in range(len(candidates) - 1, index - 1, -1):
            selected.append(candidates[position])
            search(position + 1, selected)
            selected.pop()

    search(0, [])
    return best
