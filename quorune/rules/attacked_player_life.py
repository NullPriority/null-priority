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


def attacked_life(host, seat):
    """Read live pools through the ledger and departed seats from retained facts."""
    from ..team import TeamLedger

    player = host.state.players.get(seat)
    if player is None or type(player.life) is not int:
        raise ValueError("Attacked-player life requires retained integer life")
    if seat not in host.active_seats:
        value = getattr(host.state, "departed_life", {}).get(seat, player.life)
        if type(value) is not int:
            raise ValueError("Invalid departed life snapshot")
        return value
    return TeamLedger.read(host.state).value(host.state, seat, "life")


def attacked_player_life_holds(host, context, *, source_object_id, controller):
    """Use the original attacked player and the ability controller's live opponents."""
    _transition, _attacker, assignment = _original_attack_assignment(context, source_object_id)
    if assignment.recipient.kind is not AttackRecipientKind.PLAYER or controller not in host.active_seats:
        return False
    from ..team import TeamLedger

    teams = TeamLedger.read(host.state)
    life = attacked_life(host, assignment.recipient.reference)
    return all(attacked_life(host, seat) <= life for seat in host.active_seats
               if teams.are_opponents(controller, seat))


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
    life = attacked_life(host, attacked)
    return all(attacked_life(host, seat) <= life for seat in host.active_seats)



GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY = "trigger.condition.grouped_attacked_opponent_more_life"
GROUPED_OPPONENT_ATTACK_LIFE_FIELD = "grouped_attacked_opponent_has_more_life"
GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE = "grouped-attacked-opponent-life-intervening"
GROUPED_OPPONENT_ATTACK_LIFE_VARIANT = "grouped_opponent_player_attack_life"
GROUPED_OPPONENT_ATTACK_LIFE_TEMPLATE = "fixed-grouped-opponent-attack-draw-and-counter-v1"


def grouped_opponent_attack_life_condition():
    return {"field": GROUPED_OPPONENT_ATTACK_LIFE_FIELD, "op": "truthy", "value": True}


def _grouped_attacker_draw():
    return {"op": "draw", "player": "$context.player", "count": 1, "private": True}


def grouped_opponent_attack_life_effects():
    from ..counter_placement_targets import controlled_creature_two_counters_choice_effect

    return _grouped_attacker_draw(), controlled_creature_two_counters_choice_effect()


def grouped_opponent_attack_life_node_dependencies(effects, target_schema):
    from ..counter_placement_targets import controlled_creature_counter_choice_dependencies
    from .fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY

    if (target_schema is not None or thaw_value(effects) != list(grouped_opponent_attack_life_effects())
            or type(effects[0]["count"]) is not int or effects[0]["private"] is not True):
        return ()
    counter = controlled_creature_counter_choice_dependencies(effects[1])
    return (
        GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY, FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY,
        "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
        "zone.draw.library_to_hand", *counter,
    )


def grouped_opponent_attack_life_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..counter_placement_targets import (
        CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD, CONTROLLED_CREATURE_TWO_COUNTERS_CHOICE_VERSION,
    )
    from .attacking_opponent_library_exile import ATTACKED_PLAYER_OR_WALKER_EVENT
    from .effect_shape_walkers import nested_effects

    condition = thaw_value(program.event_condition)
    marked = (
        GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE in program.coverage
        or GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY in program.capability_dependencies
        or (isinstance(condition, Mapping) and condition.get("field") == GROUPED_OPPONENT_ATTACK_LIFE_FIELD)
        or any(effect.get(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD) == CONTROLLED_CREATURE_TWO_COUNTERS_CHOICE_VERSION
               for effect in nested_effects((program.effects, program.handlers, program.target_schema)))
    )
    if not marked:
        return ()
    needed = grouped_opponent_attack_life_node_dependencies(program.effects, program.target_schema)
    if (not needed or (program.event, program.active_zone) != (ATTACKED_PLAYER_OR_WALKER_EVENT, "battlefield")
            or condition != grouped_opponent_attack_life_condition() or condition["value"] is not True
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition",
                    GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE} <= set(program.coverage)
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Grouped attack life requires its original untargeted intervening trigger")
    return needed


def grouped_opponent_attack_life_holds(host, context, controller, *, at_declaration=False):
    """Compare the original attacked seat against the resolving controller's other opponents."""
    from .attack_recipient_continuity import declaration_for_recipient_tracking
    from .attacking_opponent_library_exile import player_or_walker_defenders

    attack = declaration_for_recipient_tracking(context)
    defender = context.get("defender")
    players = host.state.players
    if defender not in player_or_walker_defenders(attack) or defender not in players:
        raise ValueError("Grouped attack life lost its original attacked seat")
    if not any(assignment.recipient.kind is AttackRecipientKind.PLAYER and assignment.recipient.reference == defender
               for assignment in attack.assignments):
        return False
    active = host.active_seats
    if controller not in active or at_declaration and (defender == controller or defender not in active):
        return False
    from ..team import TeamLedger

    teams = TeamLedger.read(host.state)
    defended_life = attacked_life(host, defender)
    return any(attacked_life(host, other) < defended_life for other in active
               if other != defender and teams.are_opponents(controller, other))


def grouped_attack_draw_recipient_has_left(host, item, raw_effect, effect):
    if thaw_value(raw_effect) != _grouped_attacker_draw() or effect.get("player") in host.active_seats:
        return False
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    return program is not None and GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE in program.coverage
