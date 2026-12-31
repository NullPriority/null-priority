from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ...casting_payment_keywords import (
    CastingPaymentKeywordError,
    DelveCandidate,
    DelvePaymentPlan,
)
from ...convoke import (
    ConvokeError,
    ConvokePaymentPlan,
    canonical_mana_requirements,
)
from ...printed_mana_cost_model import cast_snow_payment_kwargs

if TYPE_CHECKING:
    from .costs import CastCostHost


def _delve_candidates(
    host: CastCostHost,
    seat: str,
) -> tuple[DelveCandidate, ...]:
    result: list[DelveCandidate] = []
    for object_id in host.state.players[seat].zones["graveyard"]:
        card = host.state.cards[object_id]
        if card.zone != "graveyard" or card.owner != seat:
            continue
        result.append(
            DelveCandidate(
                ref=card.ref,
                object_id=card.object_id,
                logical_object_id=card.logical_object_id,
            )
        )
    return tuple(result)


def revalidate_delve_payment(
    host: CastCostHost,
    seat: str,
    option: Mapping[str, Any],
) -> DelvePaymentPlan | None:
    raw = option.get("delve_payment")
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise CastingPaymentKeywordError("Delve payment snapshot must be an object")
    plan = DelvePaymentPlan.from_dict(raw)
    post_delve = plan.remaining_dict
    final_requirements = canonical_mana_requirements(
        option.get("requirements") or {}
    )
    raw_convoke = option.get("convoke_payment")
    if raw_convoke is not None:
        try:
            convoke_plan = ConvokePaymentPlan.from_dict(raw_convoke)
        except ConvokeError as exc:
            raise CastingPaymentKeywordError(
                "The payment following Delve has a malformed Convoke plan"
            ) from exc
        # The mixed owner spends generic mana on Improvise before Convoke.
        # Require those taps to be distinct from fixed costs and contributions.
        from .mixed_tap_payment import MIXED_TAP_PAYMENT_FIELD

        if MIXED_TAP_PAYMENT_FIELD in option:
            mixed = option[MIXED_TAP_PAYMENT_FIELD]
            refs = mixed.get("improvise_cards") if isinstance(mixed, Mapping) else None
            fixed = {row["object_ref"] for row in option.get("fixed_additional_tap_payment", {}).get("objects", ())}
            taps = option.get("selected_tap_cost_cards", [])
            if (not isinstance(refs, list) or any(type(ref) is not str for ref in refs)
                    or len(set(refs)) != len(refs) or not isinstance(taps, list)
                    or not set(refs).issubset(taps)
                    or set(refs).intersection(fixed) or set(refs).intersection(convoke_plan.selected_refs)):
                raise CastingPaymentKeywordError("Invalid mixed taps following Delve")
            post_delve["GENERIC"] -= len(refs)
        remainder_matches = (
            convoke_plan.requirement_dict == post_delve
            and convoke_plan.remaining_dict == final_requirements
        )
    else:
        fixed_refs={row['object_ref'] for row in option.get('fixed_additional_tap_payment',{}).get('objects',())}
        tap_refs = tuple(ref for ref in option.get("selected_tap_cost_cards", ()) if ref not in fixed_refs)
        expected_final = dict(post_delve)
        expected_final["GENERIC"] -= len(tap_refs)
        remainder_matches = (
            expected_final["GENERIC"] >= 0
            and expected_final == final_requirements
        )
    if not remainder_matches:
        raise CastingPaymentKeywordError(
            "Delve payment remainder does not match the cast cost"
        )
    current_by_id = {
        candidate.object_id: candidate
        for candidate in _delve_candidates(host, seat)
    }
    for selected in plan.selected:
        if current_by_id.get(selected.object_id) != selected:
            raise CastingPaymentKeywordError(
                "A selected Delve card changed zone or identity"
            )
    recorded = tuple(
        str(ref)
        for selection in option.get("selected_additional_costs", ())
        if str(selection.get("kind") or "") == "delve"
        for ref in selection.get("cards", ())
    )
    if recorded != plan.selected_refs:
        raise CastingPaymentKeywordError(
            "Delve payment refs do not match the cast-cost plan"
        )
    return plan


def _apply_delve(
    host: CastCostHost,
    seat: str,
    option: dict[str, Any],
    response: Mapping[str, Any],
    *,
    hint: bool,
    spend_context: Any,
    followed_by_tap_payment: bool,
    choice_schema: dict[str, Any],
) -> bool:
    candidates = _delve_candidates(host, seat)
    original = canonical_mana_requirements(option["requirements"])
    maximum = min(len(candidates), original["GENERIC"])
    choice_schema["delve_cards"] = {
        "type": "object_ref_array",
        "minimum": 0,
        "maximum": maximum,
        "legal_refs": [candidate.ref for candidate in candidates],
        "zone": "graveyard",
        "destination": "exile",
        "payment": "delve",
    }
    selected: tuple[DelveCandidate, ...]
    if hint:
        count = maximum if followed_by_tap_payment else -1
        if not followed_by_tap_payment:
            for candidate_count in range(maximum + 1):
                remaining = dict(original)
                remaining["GENERIC"] -= candidate_count
                if host._cost_is_affordable(
                    seat,
                    remaining,
                    spend_context=spend_context,
                    **cast_snow_payment_kwargs(option),
                ):
                    count = candidate_count
                    break
        if count < 0:
            return False
        selected = candidates[:count]
        option.setdefault("recommended_payment_refs", {})["delve_cards"] = [
            candidate.ref for candidate in selected
        ]
    else:
        raw_values = response.get("delve_cards", [])
        if not isinstance(raw_values, (list, tuple)) or any(
            type(value) is not str for value in raw_values
        ):
            return False
        values = tuple(raw_values)
        by_ref = {candidate.ref: candidate for candidate in candidates}
        if (
            len(values) != len(set(values))
            or len(values) > maximum
            or any(value not in by_ref for value in values)
        ):
            return False
        selected = tuple(by_ref[value] for value in values)
    remaining = dict(original)
    remaining["GENERIC"] -= len(selected)
    plan = DelvePaymentPlan(
        original_requirements=tuple(original.items()),
        remaining_requirements=tuple(remaining.items()),
        selected=selected,
    )
    option["requirements"] = remaining
    option["delve_payment"] = plan.to_dict()
    if selected:
        option.setdefault("selected_additional_costs", []).append(
            {"kind": "delve", "cards": list(plan.selected_refs)}
        )
    return True
