"""Pin one damaged object's same-turn death to its original activating player."""

from dataclasses import replace

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..selection.target_query import target_identity_matches_snapshot
from ..trigger_processing import TriggerProcessingOwner, schedule_delayed_trigger


CAPABILITY = "trigger.delayed.target_death_experience"
MECHANIC = "target-death-experience-after-damage"
EVENT = "permanent.graveyard.target-death-experience.v1"
ACTION = "target_death_experience"
VERSION = 15
IDENTITY = "target_death_experience_object"
INSTRUCTION = FrozenMap({
    "op": "schedule_fixed_object_action", "schema_version": VERSION, "object": "$target.0",
    "action": ACTION, "timing": "if_target_dies_this_turn",
})
DAMAGE = FrozenMap({"op": "damage", "source": "$source", "target": "$target.0", "amount": 1})
TARGET = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
    "controller_relation": "opponent", "count": 1,
})
RESULT = FrozenMap({
    "op": "place_player_counters", "subjects": "controller", "source": "$stack",
    "counter": "experience", "amount": 1,
})


def uses_experience_death_schedule(effect):
    return effect.get("op") == INSTRUCTION["op"] and (effect.get("action") == ACTION or effect.get("schema_version") == VERSION)


def validate_experience_schedule(effect, *, compiled):
    if (type(effect.get("schema_version")) is not int
            or FrozenMap({**effect, "object": "$target.0"}) != INSTRUCTION):
        raise ValueError("Experience death scheduling requires its original version and action")
    if compiled:
        if effect["object"] != "$target.0":
            raise ValueError("Experience death scheduling requires its original target slot")
    else:
        ContinuousObjectIdentity.from_dict(effect["object"])


def node_dependencies(*, effects, target_schema, cost_schema, active_zone):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed
    from .damage_capability_shapes import fixed_damage_node_capabilities

    if (len(effects) != 2 or FrozenMap(effects[0]) != DAMAGE or type(effects[0]["amount"]) is not int
            or FrozenMap(effects[1]) != INSTRUCTION or type(effects[1]["schema_version"]) is not int
            or target_schema is None or FrozenMap(target_schema) != TARGET
            or active_zone != "battlefield" or not plain_tap_activation_price_is_closed(cost_schema)):
        return ()
    damage = fixed_damage_node_capabilities(
        effects=(effects[0],), target_schema=target_schema, mechanic_ids=("cr-115-targets", "cr-120-damage"),
    )
    if not damage:
        return ()
    return tuple(sorted({
        CAPABILITY, "counter.producer.fixed_player_effect", "trigger.delayed.fixed_object_action",
        "trigger.event.normalized_zone_change", "trigger.placement.apnap", *damage,
    }))


def program_dependencies(program):
    required = node_dependencies(effects=program.effects, target_schema=program.target_schema,
                                 cost_schema=program.cost_schema, active_zone=program.active_zone)
    from ..compiler.activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if (not required or program.event != "activate" or program.event_condition is not None
            or program.destination is not None or len(program.handlers) != 1):
        raise ValueError("Experience death scheduling needs its complete original tap activation")
    ability, = activated_abilities_from_descriptors(program.handlers)
    if (program.ability_id != f"ability:{ability.ability_id}" or ability.builtin_semantic_key != program.key
            or ability.mana_ability or ability.sorcery_speed or ability.activation_conditions
            or ability.target_schema is None or FrozenMap(ability.target_schema) != TARGET
            or not plain_tap_activation_price_is_closed(activated_ability_cost(ability))):
        raise ValueError("Experience death scheduling requires the original activation catalog")
    return required


def bind_experience_schedule(host, item):
    target = host._semantic_value("$target.0", item)
    snapshot = item.context.get("target_snapshots", {}).get(target, {})
    if (not isinstance(target, str) or not snapshot.get("object_id") or snapshot.get("zone_change_counter") is None
            or not target_identity_matches_snapshot(host, target, snapshot)):
        return None
    card = host.state.cards.get(snapshot["object_id"])
    if card is None or card.zone != "battlefield":
        return None
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    return {**INSTRUCTION, "object": identity.to_dict()}


def schedule_experience_death(host, effect, instruction, actor):
    from ..delayed_object_actions import _target_death_return_item

    item = _target_death_return_item(host, effect, actor)
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind != "activated_ability" or program is None or not host.semantic_program_is_current_trusted(program)
            or not set(program_dependencies(program)) <= set(program.capability_dependencies)
            or FrozenMap(instruction) != FrozenMap(bind_experience_schedule(host, item) or {})):
        raise GameRuleError("Experience death scheduling lost its original activated source and target")
    source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    watched = ContinuousObjectIdentity.from_dict(instruction["object"])
    return schedule_delayed_trigger(
        host, controller=actor, label="Gain experience for the watched creature's death",
        event_kind=EVENT, condition={IDENTITY: watched.to_dict()}, stack_template={},
        source_object_id=source.object_id, source_logical_object_id=source.logical_object_id,
        referred_object_ids=(watched.object_id,), once=True, expires_turn_sequence=host.state.turn_sequence,
    ).ref


def collect_experience_death(host, occurrence, pending):
    if (occurrence.origin, occurrence.destination) != ("battlefield", "graveyard"):
        return
    watched = ContinuousObjectIdentity(occurrence.object_id, occurrence.previous_logical_object_id)
    condition = {IDENTITY: watched.to_dict()}
    owner = TriggerProcessingOwner(host)
    for trigger in owner.matching_delayed_triggers(EVENT, condition):
        if (trigger.condition != condition or trigger.once is not True
                or trigger.expires_turn_sequence != trigger.created_turn_sequence
                or trigger.referred_object_ids != [watched.object_id] or trigger.stack_template):
            raise GameRuleError("Experience death requires its original same-turn watcher")
        if trigger.controller in host.active_seats:
            pending.append(owner.materialize_delayed_trigger(replace(
                trigger, stack_template={"context": {"dynamic_effects": [dict(RESULT)]}},
            )))
