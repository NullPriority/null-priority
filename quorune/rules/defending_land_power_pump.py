"""Grow an attacking creature until end of turn by the defending player's live lands."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackTransitionEvent
from ..continuous_effect_state import ResolutionEffectSource
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects


FIELD = "defending_player_land_power_pump_version"
CAPABILITY = "continuous.resolution.defending_player_land_power_pump"
TEMPLATE = "fixed-source-defending-land-power-pump-v1"
EVENT = "creature.attacks"
_SOURCE_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
_DEPENDENCIES = (
    CAPABILITY,
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "state_query.permanent.public_state_predicate",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)


def defending_land_power_pump_instruction():
    return {
        "op": "modify_stats_until_end_of_turn",
        "card": "$source.zone_object",
        "power": 1,
        "toughness": 0,
        FIELD: 1,
    }


def current_land_count(host, controller):
    from ..object_predicate import ObjectQuerySpec
    from ..object_query import object_matches_query

    if controller not in host.active_seats:
        return 0
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("land",), controller=controller)
    return sum(
        object_matches_query(host._public_object_query_result(card), query)
        for card in host.state.cards.values()
        if card.zone == "battlefield" and card.controller == controller and not card.phased_out
    )


def defending_land_power_pump_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if len(effects) != 1 or target_schema is not None or cost_schema is not None:
        return ()
    effect = thaw_value(effects[0])
    if ("cr-611-continuous-effects" not in mechanic_ids
            or type(effect.get(FIELD)) is not int
            or type(effect.get("power")) is not int
            or type(effect.get("toughness")) is not int
            or effect != defending_land_power_pump_instruction()):
        return ()
    return _DEPENDENCIES


def defending_land_power_pump_runtime_dependencies(program):
    if (
        CAPABILITY not in program.capability_dependencies
        and not any(FIELD in effect for effect in nested_effects((*program.effects, *program.handlers)))
    ):
        return ()
    required = defending_land_power_pump_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        cost_schema=program.cost_schema, mechanic_ids=program.coverage,
    )
    if (
        not required or (program.event, program.active_zone) != (EVENT, "battlefield")
        or thaw_value(program.event_condition) != _SOURCE_CONDITION
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.handlers
    ):
        raise ValueError("Defending-land power pump requires the original attacker's attack trigger")
    return required


def resolve_defending_land_power_pump(host, effect, card, *, actor):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((frame for frame in host.state.stack if frame.ref == source.stack_ref), None)
    if (
        item is None or item.kind != "triggered_ability" or item.controller != actor
        or item.context.get("event") != EVENT
        or item.context.get("currently_resolving") is not True
        or item.source_object_id != source.object_id
        or item.context.get("source_logical_object_id") != source.logical_object_id
        or (card.object_id, card.logical_object_id, card.ref) != (source.object_id, source.logical_object_id, source.card_ref)
        or effect.get("card") != card.ref
    ):
        raise ValueError("Defending-land power pump must use its own resolving attacker")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Defending-land power pump requires its trusted trigger")
    required = defending_land_power_pump_runtime_dependencies(program)
    expected = {**thaw_value(program.effects[0]), "card": card.ref} if required else None
    raw = {key: val for key, val in effect.items() if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    if expected != raw or any(type(raw.get(key)) is not int for key in (FIELD, "power", "toughness")):
        raise ValueError("Defending-land power pump differs from its committed instruction")
    transition = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    attacker = next((row for row in transition.participants if row.object_id == item.source_object_id), None)
    assignment = next((row for row in transition.assignments if row.attacker_object_id == item.source_object_id), None)
    if (attacker is None or assignment is None or transition.transition_id != item.context.get("event_id")
            or attacker.reference != item.context.get("card")
            or attacker.controller != item.context.get("controller")
            or assignment.recipient.reference != item.context.get("defender")
            or assignment.recipient.defending_player != item.context.get("defending_player")):
        raise ValueError("Defending-land power pump lost its original defending player")
    defender = assignment.recipient.defending_player
    state = host.state
    if (card.zone == "battlefield" and not card.phased_out
            and card.logical_object_id == attacker.logical_object_id
            and state.phase == "combat" and state.turn_sequence == transition.turn_sequence):
        attack_target = state.combat.attackers.get(card.object_id)
        if attack_target is not None:
            defender = host._defending_player_for_attacker(card.object_id, attack_target)
    if defender not in host.active_seats:
        return 0
    return current_land_count(host, defender)
