"""Lae'zel's Acrobatics: exile nontoken creatures you control, roll d20, delayed owner return."""

from __future__ import annotations

from collections.abc import Mapping

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .rdup_6_common import controlled_battlefield_creatures, resolve_die_roll_receipt


CAPABILITY = "zone.exile_return.mass_self_nontoken_d20_table"
MECHANIC = "laezels-acrobatics-d20-blink"
MARKER_FIELD = "laezels_acrobatics_d20_version"
RETURN_FIELD = "laezels_acrobatics_return_version"
OUTCOME_CONTEXT = "bound_laezels_acrobatics_roll"
SIDES = 20
DEPENDENCIES = (
    CAPABILITY,
    "permanent.exile.effect",
    "zone.change.destination_replacement",
    "trigger.delayed.fixed_object_action",
    "trigger.placement.apnap",
)


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def return_effect_spec(cohort: list[list[str]]) -> dict[str, object]:
    return {"op": "move_if_in_zone", RETURN_FIELD: 1, "cohort": cohort}


def _exile_cohort(host, cards: list, *, reason: str) -> list[list[str]]:
    if not cards:
        return []
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "exile") for card in cards],
        reason=reason,
    )
    cohort: list[list[str]] = []
    for card in cards:
        current = host.state.cards.get(card.object_id)
        if current is not None and current.zone == "exile":
            cohort.append([current.object_id, current.logical_object_id])
    return cohort


def _return_cohort_to_owners(host, cohort: list[list[str]], *, reason: str) -> list:
    eligible = []
    owners: dict[str, str] = {}
    for oid, logical_id in cohort:
        card = host.state.cards.get(oid)
        if card is not None and card.zone == "exile" and card.logical_object_id == logical_id:
            eligible.append(card)
            owners[oid] = card.owner
    if not eligible:
        return []
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield") for card in eligible],
        reason=reason,
        destination_controllers=owners,
    )
    return [
        host.state.cards[card.object_id]
        for card in eligible
        if card.object_id in host.state.cards and host.state.cards[card.object_id].zone == "battlefield"
    ]


def bind_laezels_acrobatics(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    data = thaw_value(raw_effect)
    if data != effect_spec():
        raise GameRuleError("Malformed Lae'zel's Acrobatics instruction")
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Lae'zel's Acrobatics requires its resolving spell")
    controller = item.controller
    if controller not in host.active_seats:
        return None
    # Step 1: exile all nontoken creatures you control.
    cohort = _exile_cohort(
        host,
        controlled_battlefield_creatures(host, controller, include_tokens=False),
        reason="Lae'zel's Acrobatics",
    )
    # Step 2: roll a d20 (records deterministic receipt on item.context).
    roll = resolve_die_roll_receipt(
        host,
        item,
        instruction_pointer=instruction_pointer,
        outcome_context=OUTCOME_CONTEXT,
        sides=SIDES,
        error_message="Lae'zel's Acrobatics roll receipt is stale or malformed",
    )
    # Step 3: on 10-20, return those cards under owners' control, then exile them again.
    if 10 <= roll <= 20 and cohort:
        returned = _return_cohort_to_owners(host, cohort, reason="Lae'zel's Acrobatics (10-20 return)")
        cohort = _exile_cohort(host, returned, reason="Lae'zel's Acrobatics (10-20 re-exile)")
    if not cohort:
        return None
    # Step 4: schedule delayed return at beginning of next end step (CR 603.7).
    from ..trigger_processing import DelayedTriggerOrigin, schedule_delayed_trigger

    origin = DelayedTriggerOrigin.resolving(item, spell=host.state.cards.get(item.card_object_id))
    schedule_delayed_trigger(
        host,
        controller=controller,
        label="Return exiled cards (Lae'zel's Acrobatics)",
        event_kind="step.begin",
        condition={"step": "end"},
        stack_template={"context": {"dynamic_effects": [return_effect_spec(cohort)]}},
        once=True,
        origin=origin,
    )
    return None


def apply_laezels_acrobatics_return(host, effect: Mapping[str, object], *, actor: str, reason: str) -> list[str]:
    data = thaw_value(effect)
    if (
        not isinstance(data, Mapping)
        or data.get("op") != "move_if_in_zone"
        or data.get(RETURN_FIELD) != 1
        or not isinstance(data.get("cohort"), (list, tuple))
    ):
        raise GameRuleError("Malformed Lae'zel's Acrobatics return effect")
    cohort = []
    for entry in data["cohort"]:
        if (
            not isinstance(entry, (list, tuple))
            or len(entry) != 2
            or any(type(v) is not str or not v for v in entry)
        ):
            raise GameRuleError("Malformed Lae'zel's Acrobatics cohort identity")
        cohort.append([entry[0], entry[1]])
    returned = _return_cohort_to_owners(host, cohort, reason=reason)
    return [card.ref for card in returned]
