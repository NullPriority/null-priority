"""Resolve optional combat reselection without a second declaration (CR 508.7)."""
from dataclasses import dataclass

from .combat_relationship_state import AttackDeclarationAssignment, CombatRelationshipStateError, reselect_attack
from .errors import GameRuleError
from .rules.attacking_card_entry import AttackingEntryRecipient, is_attacking_player


@dataclass(frozen=True, slots=True)
class ReselectAttackIntent:
    actor: str
    attacker_id: str
    logical_id: str
    recipient: AttackingEntryRecipient


def commit_reselection(host, intent):
    combat = host.state.combat
    card = host.state.cards.get(intent.attacker_id)
    if (card is None or card.logical_object_id != intent.logical_id
            or not is_attacking_player(host, card.controller)
            or intent.actor not in host.active_seats
            or card.zone != "battlefield" or card.phased_out
            or card.object_id not in combat.attackers
            or card.attacking != combat.attackers[card.object_id]
            or "creature" not in host._type_parts(host._effective_card_data(card)["type_line"])[0]):
        raise GameRuleError("The original creature is no longer attacking")
    recipient = intent.recipient
    details = host._attack_target_details(card.controller, recipient.reference)
    if (details is None or details["target"] != recipient.reference
            or details.get("logical_object_id") != recipient.logical_object_id):
        raise GameRuleError("The selected attack recipient is stale or invalid")
    try:
        assignment = AttackDeclarationAssignment(
            card.object_id, details["target"], details["kind"], details["defending_player"], recipient.logical_object_id,
        )
        reselect_attack(
            host, assignment, actor=intent.actor, effect_controller=intent.actor, attacker_logical_id=intent.logical_id,
        )
    except CombatRelationshipStateError as exc:
        raise GameRuleError(str(exc)) from exc
    return assignment.target
