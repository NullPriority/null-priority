"""Mishra, Claimed by Gix: attack-declaration drain/gain and conditional attacking meld."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..meld_entry import _printed_meld_front
from ..meld_model import MELD_CAPABILITY, MELD_PAIR_FIELD, MeldPairSpec, _name_key
from ..meld_resolution import resolve_triggered_exile_and_meld
from ..replacement.immutable import FrozenMap, thaw_value
from .attacking_card_entry import ATTACKING_CARD_ENTRY_CAPABILITY, AttackingEntryRecipient


SOURCE_NAME = "Mishra, Claimed by Gix"
PARTNER_NAME = "Phyrexian Dragon Engine"
RESULT_NAME = "Mishra, Lost to Phyrexia"
MELD_PAIR = MeldPairSpec(SOURCE_NAME, PARTNER_NAME, RESULT_NAME)

CAPABILITY = "trigger.attack.mishra_drain_meld"
MARKER_FIELD = "mishra_attack_drain_meld_version"
MECHANIC = "mishra-claimed-by-gix-attack-drain-meld"
TEMPLATE = "mishra-attack-drain-and-meld-v1"
OPERATION = "move_if_in_zone"
CHOICE_OPERATION = "choose_mishra_meld_attack_recipient"
CHOICE_HANDLER_ID = "choice.trigger.mishra-meld-attack-recipient.v1"

DEPENDENCIES = (
    CAPABILITY,
    MELD_CAPABILITY,
    "life.change.effect",
    "zone.composition.departure_order",
    "zone.composition.destination_result",
    "continuous.characteristics.composition_copiable_values",
    ATTACKING_CARD_ENTRY_CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


def event_condition() -> dict[str, str]:
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def effect_spec() -> dict[str, Any]:
    return {
        "op": OPERATION,
        MARKER_FIELD: 1,
        MELD_PAIR_FIELD: MELD_PAIR.to_dict(),
    }


def uses_mishra_attack_meld(effect: Any) -> bool:
    return isinstance(effect, Mapping) and MARKER_FIELD in effect


def mishra_attack_meld_runtime_dependencies(program) -> tuple[str, ...]:
    """Validate Mishra's attack-meld trigger without loosening Hanweir activations."""
    from .effect_shape_walkers import nested_effects

    if not any(uses_mishra_attack_meld(eff) for eff in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != ("creature.attacks", "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(effect_spec())
    ):
        raise ValueError("Mishra, Claimed by Gix requires its exact attack trigger")
    return DEPENDENCIES


def _is_creature_on_battlefield(host, card) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    data = host._effective_card_data(card)
    return "creature" in host._type_parts(str(data.get("type_line") or ""))[0]


def count_attacking_creatures(host) -> int:
    """CR 608.2h: count all currently attacking creatures on the battlefield."""
    count = 0
    for card in host.state.cards.values():
        if bool(card.attacking) and _is_creature_on_battlefield(host, card):
            count += 1
    return count


def apply_drain_and_gain(host, controller: str, *, reason: str = SOURCE_NAME) -> int:
    """Each active opponent loses X life and controller gains X life (CR 119.3, 119.4)."""
    from ..life_state import LifeChange, commit_life_changes, plan_life_changes
    from ..team import TeamLedger

    del reason
    x = count_attacking_creatures(host)
    if x <= 0:
        return 0
    ledger = TeamLedger.read(host.state)
    opponents = [
        seat for seat in host.active_seats
        if seat != controller and ledger.are_opponents(controller, seat)
    ]
    changes = [LifeChange(player=seat, amount=-x) for seat in opponents]
    changes.append(LifeChange(player=controller, amount=x))
    plan = plan_life_changes(host, tuple(changes))
    commit_life_changes(host, plan)
    return x


def _current_eligible_source(host, item, actor: str):
    source = host.state.cards.get(item.source_object_id or "")
    expected_logical = item.context.get("source_logical_object_id")
    if (
        source is None
        or (expected_logical is not None and source.logical_object_id != expected_logical)
        or not _is_creature_on_battlefield(host, source)
        or not bool(source.attacking)
        or source.owner != actor
        or source.controller != actor
        or source.is_token
        or not source.is_card_object
        or _printed_meld_front(host, source, SOURCE_NAME) is None
    ):
        return None
    return source


def eligible_meld_partners(host, item, actor: str) -> tuple[Any, ...]:
    """Return physical attacking Phyrexian Dragon Engine cards owned and controlled by actor."""
    source = _current_eligible_source(host, item, actor)
    if source is None:
        return ()
    target_key = _name_key(PARTNER_NAME)
    partners = []
    for card in host.state.cards.values():
        if card.object_id == source.object_id:
            continue
        if (
            not _is_creature_on_battlefield(host, card)
            or not bool(card.attacking)
            or card.owner != actor
            or card.controller != actor
            or card.is_token
            or not card.is_card_object
            or _printed_meld_front(host, card, PARTNER_NAME) is None
        ):
            continue
        data = host._effective_card_data(card)
        name = str(data.get("name") or "")
        if name and _name_key(name) == target_key:
            partners.append(card)
    return tuple(sorted(partners, key=lambda c: c.ref))


def legal_attack_recipients(host, actor: str) -> tuple[AttackingEntryRecipient, ...]:
    """CR 508.4: legal defending players, planeswalkers they control, and battles they protect."""
    from ..team import TeamLedger

    ledger = TeamLedger.read(host.state)
    opponents = tuple(
        seat for seat in host.active_seats
        if seat != actor and ledger.are_opponents(actor, seat)
    )
    if not opponents:
        return ()
    recipients: dict[str, AttackingEntryRecipient] = {
        seat: AttackingEntryRecipient(seat, None) for seat in opponents
    }
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        types = set(host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0])
        if "planeswalker" in types and card.controller in opponents:
            recipients[card.ref] = AttackingEntryRecipient(card.ref, card.logical_object_id)
        elif "battle" in types and card.battle_protector in opponents:
            recipients[card.ref] = AttackingEntryRecipient(card.ref, card.logical_object_id)
    seat_order = {seat: idx for idx, seat in enumerate(host.seats)}
    return tuple(
        sorted(
            recipients.values(),
            key=lambda r: (0 if r.reference in seat_order else 1, seat_order.get(r.reference, 0), r.reference),
        )
    )


def execute_mishra_exile_and_meld(
    host,
    item,
    *,
    actor: str,
    partner_ref: str,
    recipient: AttackingEntryRecipient | None,
    reason: str = SOURCE_NAME,
    replacement_selections=(),
) -> tuple[str, ...]:
    """Verify both attacking cards at commit time, exile simultaneously, and meld attacking."""
    source = _current_eligible_source(host, item, actor)
    if source is None:
        return ()
    partners = {card.ref: card for card in eligible_meld_partners(host, item, actor)}
    partner = partners.get(partner_ref)
    if partner is None:
        return ()
    chosen_recipient = recipient
    if chosen_recipient is not None:
        legal = {r.reference: r for r in legal_attack_recipients(host, actor)}
        matched = legal.get(chosen_recipient.reference)
        if matched is None or matched.logical_object_id != chosen_recipient.logical_object_id:
            return ()
        chosen_recipient = matched
    return resolve_triggered_exile_and_meld(
        host,
        source,
        partner,
        actor=actor,
        spec=MELD_PAIR,
        reason=reason,
        tapped=True,
        attacking_recipient=chosen_recipient,
        replacement_selections=replacement_selections,
    )


def execute_mishra_attack_trigger(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int,
) -> dict[str, Any] | None:
    """Resolve Mishra's attack trigger in `prepare_source_bound_resolution`."""
    del instruction_pointer
    actor = item.controller
    stage = raw_effect.get("stage")
    if stage == "commit":
        partner_ref = raw_effect.get("partner_ref")
        if type(partner_ref) is not str or not partner_ref:
            raise ValueError("Mishra meld commit requires a partner reference")
        raw_recipient = raw_effect.get("recipient")
        recipient = None
        if raw_recipient is not None:
            recipient = AttackingEntryRecipient.from_dict(thaw_value(raw_recipient))
        execute_mishra_exile_and_meld(
            host,
            item,
            actor=actor,
            partner_ref=partner_ref,
            recipient=recipient,
            replacement_selections=tuple(raw_effect.get("_replacement_selections") or ()),
        )
        return None
    if stage is not None:
        raise ValueError(f"Unknown Mishra attack trigger stage: {stage!r}")
    if thaw_value(raw_effect.get(MELD_PAIR_FIELD)) != MELD_PAIR.to_dict():
        raise ValueError("Mishra attack trigger requires its exact printed meld pair")
    apply_drain_and_gain(host, actor, reason=SOURCE_NAME)
    partners = eligible_meld_partners(host, item, actor)
    if not partners:
        return None
    recipients = legal_attack_recipients(host, actor)
    if len(partners) == 1 and len(recipients) <= 1:
        execute_mishra_exile_and_meld(
            host,
            item,
            actor=actor,
            partner_ref=partners[0].ref,
            recipient=recipients[0] if recipients else None,
            replacement_selections=tuple(raw_effect.get("_replacement_selections") or ()),
        )
        return None
    return {
        "op": CHOICE_OPERATION,
        "schema_version": 1,
        "player": actor,
        "partners": [
            {"ref": card.ref, "object_id": card.object_id, "logical_object_id": card.logical_object_id}
            for card in partners
        ],
        "recipients": [r.to_dict() for r in recipients],
        MELD_PAIR_FIELD: MELD_PAIR.to_dict(),
    }
