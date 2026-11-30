"""Evaluate the life comparison attached to a sealed player attack."""

from collections.abc import Mapping

from ..attack_transition_model import AttackRecipientKind, AttackTransitionEvent
from ..replacement.immutable import thaw_value


ATTACKED_PLAYER_LIFE_FIELD = 'attacked_player_life_is_maximum'
ATTACKED_PLAYER_LIFE_COVERAGE = 'attacked_player_life_intervening'
ATTACKED_PLAYER_LIFE_CAPABILITY = 'trigger.condition.attacked_player_life'
MOST_LIFE_ATTACK_FIELD = "source_currently_attacks_player_with_most_life"
MOST_LIFE_ATTACK_COVERAGE = "source_most_life_attack_intervening"
MOST_LIFE_ATTACK_VARIANT = "first_source_attack_player_with_most_life"
MOST_LIFE_ATTACK_BINDING_TEMPLATE = "fixed-counter-first-most-life-attack-extra-combat-v1"


def first_most_life_attack_condition():
    from .qualified_attacks import first_source_attack_condition

    return {"all": [
        *first_source_attack_condition()["all"],
        {"field": MOST_LIFE_ATTACK_FIELD, "op": "truthy", "value": True},
    ]}


def attacked_player_life_condition():
    return {'all': [
        {'field': 'card', 'op': 'eq', 'value': '$source.ref'},
        {'field': ATTACKED_PLAYER_LIFE_FIELD, 'op': 'truthy', 'value': True},
    ]}


def _contains_life_condition(value):
    if isinstance(value, Mapping):
        return value.get('field') == ATTACKED_PLAYER_LIFE_FIELD or any(
            _contains_life_condition(child) for child in value.values()
        )
    return isinstance(value, (list, tuple)) and any(_contains_life_condition(child) for child in value)


def attacked_player_life_runtime_dependencies(program):
    coverage = set(program.coverage)
    if ATTACKED_PLAYER_LIFE_COVERAGE not in coverage and not _contains_life_condition(program.event_condition):
        return ()
    if (
        program.event != 'creature.attacks' or program.active_zone != 'battlefield'
        or not {'intervening_condition', ATTACKED_PLAYER_LIFE_COVERAGE} <= coverage
        or thaw_value(program.event_condition) != attacked_player_life_condition()
    ):
        raise ValueError('Attacked-player life requires one closed self-attack condition with a resolution recheck')
    return (ATTACKED_PLAYER_LIFE_CAPABILITY,)


def _original_attack_assignment(context, source_object_id):
    transition = AttackTransitionEvent.from_dict(context.get('attack_transition'))
    attacker = next((row for row in transition.participants if row.object_id == source_object_id), None)
    assignment = next((row for row in transition.assignments if row.attacker_object_id == source_object_id), None)
    if (
        context.get('event_id') != transition.transition_id or attacker is None or assignment is None
        or attacker.reference != context.get('card') or attacker.controller != context.get('controller')
        or assignment.recipient.reference != context.get('defender')
        or assignment.recipient.defending_player != context.get('defending_player')
    ):
        raise ValueError('Attacked-player life lost its original attack assignment')
    return transition, attacker, assignment


def attacked_player_life_holds(host, context, *, source_object_id, controller):
    """Use the original attacked player and the ability controller's live opponents."""
    _transition, _attacker, assignment = _original_attack_assignment(context, source_object_id)
    if assignment.recipient.kind is not AttackRecipientKind.PLAYER or controller not in host.active_seats:
        return False
    players = host.state.players
    defender = players.get(assignment.recipient.reference)
    if defender is None:
        raise ValueError('Attacked-player life requires retained facts for the attacked player')
    # CR 800.4i retains the attacked player's life after departure.
    return all(players[seat].life <= defender.life for seat in host.active_seats if seat != controller)


def source_attacks_player_with_most_life(host, context, *, source_object_id):
    """Check the original declaration and the attacker's current direct player attack."""
    transition, attacker, assignment = _original_attack_assignment(context, source_object_id)
    state = host.state
    source = state.cards.get(source_object_id)
    if (assignment.recipient.kind is not AttackRecipientKind.PLAYER or transition.turn_sequence != state.turn_sequence
            or state.phase != "combat" or not state.combat.attackers_declared or source is None
            or source.zone != "battlefield" or source.phased_out or source.logical_object_id != attacker.logical_object_id
            or source.controller != attacker.controller):
        return False
    attacked = state.combat.attackers.get(source_object_id)
    if attacked != source.attacking or attacked not in state.players:
        return False
    # Retained player facts are available even if a seat has left the game.
    life = state.players[attacked].life
    return all(state.players[seat].life <= life for seat in host.active_seats)
