"""Track the current or last-known recipient of an original declared attacker."""

from collections.abc import Mapping

from ..attack_transition_model import (
    AttackRecipient, AttackRecipientKind, AttackTransitionEvent, AttackTransitionParticipant,
)
from ..trigger_processing import pin_trigger_context_entry


ATTACK_RECIPIENT_DEPARTURES = "attack_recipient_departures"


def new_attack_recipient_tracking(event: AttackTransitionEvent) -> dict:
    return {"schema_version": 1, "transition_id": event.transition_id, "departures": {}}


def declaration_for_recipient_tracking(context: Mapping) -> AttackTransitionEvent:
    event = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    if event.active_player != context.get("player"):
        raise ValueError("Attack recipient tracking lost its declaring player")
    return event


def _ledger(context: Mapping, event: AttackTransitionEvent) -> dict:
    data = context.get(ATTACK_RECIPIENT_DEPARTURES)
    if (not isinstance(data, Mapping) or set(data) != {"schema_version", "transition_id", "departures"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["transition_id"] != event.transition_id or not isinstance(data["departures"], Mapping)):
        raise ValueError("Attack recipient tracking requires its original declaration ledger")
    attackers = _declared_attackers(event)
    if set(data["departures"]) - {attacker.logical_object_id for attacker in attackers}:
        raise ValueError("Attack recipient tracking names a creature outside the declaration")
    return dict(data["departures"])


def _declared_attackers(event: AttackTransitionEvent) -> tuple[AttackTransitionParticipant, ...]:
    participants = {participant.object_id: participant for participant in event.participants}
    return tuple(participants[assignment.attacker_object_id] for assignment in event.assignments)


def _original_on_battlefield(card, attacker) -> bool:
    return (card is not None and card.zone == "battlefield" and card.ref == attacker.reference
            and card.logical_object_id == attacker.logical_object_id)


def _current_attack_recipient(host, card) -> AttackRecipient | None:
    combat = host.state.combat
    target = combat.attackers.get(card.object_id)
    if card.phased_out or target is None or not host._combat_damage_target_exists(target, attacker_id=card.object_id):
        return None
    details = combat.attack_target_context.get(card.object_id)
    if details is None:
        details = host._attack_target_details(host.state.active_player, target)
    kind = AttackRecipientKind(details["kind"])
    logical = details.get("logical_object_id")
    if kind is not AttackRecipientKind.PLAYER and logical is None:
        logical = host._attack_target_details(host.state.active_player, target)["logical_object_id"]
    return AttackRecipient(kind, target, details["defending_player"], logical)


def pin_attack_recipient_departures(host, cards, *, error_type):
    """Capture the real combat relationship before any member of the batch moves."""
    departing = {card.object_id: card for card in cards if card.zone == "battlefield"}
    if not departing:
        return

    def capture(context):
        event = declaration_for_recipient_tracking(context)
        previous = _ledger(context, event)
        updated = dict(previous)
        for attacker in _declared_attackers(event):
            card = departing.get(attacker.object_id)
            if _original_on_battlefield(card, attacker):
                recipient = _current_attack_recipient(host, card)
                updated[attacker.logical_object_id] = recipient.to_dict() if recipient is not None else None
        if updated != previous:
            return {**new_attack_recipient_tracking(event), "departures": updated}

    try:
        pin_trigger_context_entry(host, ATTACK_RECIPIENT_DEPARTURES, capture)
    except (KeyError, TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc


def original_attack_recipients_at_recheck(host, context: Mapping) -> tuple[AttackRecipient | None, ...]:
    """Use live relationships for survivors and departure facts for old incarnations."""
    event = declaration_for_recipient_tracking(context)
    departures = _ledger(context, event)
    result = []
    for attacker in _declared_attackers(event):
        card = host.state.cards.get(attacker.object_id)
        if _original_on_battlefield(card, attacker):
            result.append(_current_attack_recipient(host, card))
        else:
            if attacker.logical_object_id not in departures:
                raise ValueError("Departed original attacker has no recipient observation")
            recipient = departures[attacker.logical_object_id]
            result.append(AttackRecipient.from_dict(recipient) if recipient is not None else None)
    return tuple(result)
