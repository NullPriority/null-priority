"""Bind source-attack damage to the controller's live equipped creature count."""

from ..attack_transition_model import AttackTransitionEvent
from ..event_player_modifier_model import DEFENDING_PLAYER_REFERENCE
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects


CAPABILITY = "damage.amount.controlled_equipped_creatures"
FIELD = "defending_player_equipped_damage_version"
TEMPLATE = "source-attack-equipped-creatures-damage-v1"
SOURCE_ATTACK = {"field": "card", "op": "eq", "value": "$source.ref"}


def effect():
    return {"op": "damage", "source": "$source", "target": DEFENDING_PLAYER_REFERENCE, FIELD: 1}


def current_equipped_creature_count(host, controller):
    from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
    from ..object_query import object_matches_query

    if controller not in host.active_seats:
        return 0
    query = ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("creature",),
        controller=controller,
        state_predicate=PermanentStatePredicateSpec(equipped=True),
    )
    return sum(
        object_matches_query(host._public_object_query_result(card), query)
        for card in host.state.cards.values()
        if card.zone == "battlefield" and card.controller == controller and not card.phased_out
    )


def damage_capabilities(value, target_schema):
    if target_schema is not None or type(value.get(FIELD)) is not int or thaw_value(value) != effect():
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    ordinary = fixed_damage_node_capabilities(
        effects=({"op": "damage", "source": "$source", "target": "$controller", "amount": 1},),
        target_schema=None, mechanic_ids=("cr-120-damage",),
    )
    return (*ordinary, CAPABILITY, "state_query.permanent.public_state_predicate") if ordinary else ()


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in row for row in nested_effects((program.effects, program.handlers)))):
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(program.event_condition) != SOURCE_ATTACK or program.cost_schema is not None
            or len(program.effects) != 1 or program.handlers or "cr-120-damage" not in program.coverage):
        raise ValueError("Equipped-creature damage requires one exact source attack")
    required = damage_capabilities(program.effects[0], program.target_schema)
    if not required:
        raise ValueError("Equipped-creature damage requires the closed non-targeted defender result")
    return (*required, "trigger.event.normalized_self_attack", "trigger.placement.apnap")


def bind_damage(host, item, raw):
    if FIELD not in raw:
        return raw
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "triggered_ability" or item.context.get("event") != "creature.attacks"
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not damage_capabilities(raw, program.target_schema) or thaw_value(program.effects[0]) != raw):
        raise ValueError("Equipped-creature damage requires its admitted attack trigger")
    transition = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    attacker = next((row for row in transition.participants if row.object_id == item.source_object_id), None)
    assignment = next((row for row in transition.assignments if row.attacker_object_id == item.source_object_id), None)
    if (attacker is None or assignment is None or transition.transition_id != item.context.get("event_id")
            or attacker.reference != item.context.get("card")
            or attacker.controller != item.context.get("controller")
            or assignment.recipient.reference != item.context.get("defender")
            or assignment.recipient.defending_player != item.context.get("defending_player")):
        raise ValueError("Equipped-creature damage lost its original defending player")
    defender = assignment.recipient.defending_player
    state = host.state
    source = state.cards.get(attacker.object_id)
    if (source is not None and source.zone == "battlefield" and not source.phased_out
            and source.logical_object_id == attacker.logical_object_id
            and state.phase == "combat" and state.turn_sequence == transition.turn_sequence):
        attack_target = state.combat.attackers.get(source.object_id)
        if attack_target is not None:
            defender = host._defending_player_for_attacker(source.object_id, attack_target)
    if defender not in host.active_seats:
        return None
    count = current_equipped_creature_count(host, item.controller)
    return {"op": "damage", "source": "$source", "target": defender, "amount": count} if count else None
