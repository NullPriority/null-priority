"""Apply one retained combat d20 result through a separate reflexive counter trigger."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ROLLED_COMBAT_COUNTER_FIELD, ReflexiveTriggerProgram
from ..replacement.immutable import FrozenMap
from .die_roll_token_count import SOURCE_COMBAT_PLAYER_CONDITION


MECHANIC = "combat-d20-reflexive-counter-set"
CHILD_FIELD = "rolled_combat_counter_result"
RECEIPT = "source_rolled_combat_counter_receipt"
DEPENDENCIES = (
    "counter.producer.fixed_permanent_target_set_effect", "counter.placement.quantity_replacement",
    "counter.producer.fixed_event_trigger",
    "target.revalidate_resolution", "trigger.event.normalized_damage", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "trigger.reflexive.fixed_action_result",
)
_TARGETS = {"zones": ["battlefield"], "categories": ["permanent"], "up_to": 2, "types_any": ["creature"]}


def die_counter_result_effect():
    return {"op": "place_counters_on_targets", ROLLED_COMBAT_COUNTER_FIELD: 1}


def die_counter_result_node_capabilities(effects, target_schema, mechanics, cost_schema):
    if MECHANIC not in mechanics and not any(ROLLED_COMBAT_COUNTER_FIELD in effect for effect in effects):
        return None
    if (MECHANIC not in mechanics or target_schema is not None or cost_schema is not None or len(effects) != 1
            or type(effects[0].get(ROLLED_COMBAT_COUNTER_FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(die_counter_result_effect())):
        return ()
    return DEPENDENCIES


def die_counter_result_runtime_dependencies(program):
    required = die_counter_result_node_capabilities(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if required is None:
        return ()
    if (not required or (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION
            or program.handlers or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Rolled counters require the complete untargeted source combat damage trigger")
    return required


def _counter_consequence(result):
    if type(result) is not int:
        raise ValueError("The reflexive counters require their one retained die result")
    return {"op": "place_counters_on_targets", "cards": "$targets", "maximum_targets": 2,
            "counter": "+1/+1", "amount": max(0, result), "source": "$source", CHILD_FIELD: 1}


def bind_counter_die(host, item, effect, *, instruction_pointer):
    from .night_shift_dice import roll_adjusted_game_die
    from .reflexive_triggers import enqueue_resolving_reflexive

    context = item.context
    program = host.semantics.get(item.semantic_key)
    source = context.get("source_logical_object_id")
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or context.get("currently_resolving") is not True
            or context.get("event") != "damage.dealt" or context.get("combat") is not True
            or context.get("target_kind") != "player" or type(context.get("amount")) is not int or context["amount"] <= 0
            or context.get("source_zone") != "battlefield" or not item.source_object_id
            or context.get("source_object_id") != item.source_object_id or type(source) is not str or not source
            or item.targets or item.controller not in host.active_seats or RECEIPT in context
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not die_counter_result_runtime_dependencies(program) or tuple(program.effects) != (FrozenMap(effect),)):
        raise ValueError("Rolled counters lost their original resolving source combat occurrence")
    result = roll_adjusted_game_die(host, item, sides=20, instruction_pointer=instruction_pointer).single_result
    consequence = ReflexiveTriggerProgram(
        (_counter_consequence(result),), _TARGETS, ("cr-122-counters", "cr-115-targets"),
        schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )
    context[RECEIPT] = {"parent": item.ref, "source": source, "result": result}
    enqueue_resolving_reflexive(host, item, consequence)


def bind_rolled_counters(host, item, effect):
    context = item.context
    receipt = context.get(RECEIPT)
    if (item.kind != "triggered_ability" or context.get("event") != "trigger.reflexive"
            or context.get("currently_resolving") is not True or not isinstance(receipt, Mapping)
            or set(receipt) != {"parent", "source", "result"}
            or receipt["parent"] != context.get("reflexive_parent") or receipt["source"] != context.get("source_logical_object_id")
            or type(effect.get(CHILD_FIELD)) is not int or type(effect.get("amount")) is not int
            or FrozenMap(effect) != FrozenMap(_counter_consequence(receipt["result"]))):
        raise ValueError("The counter result does not match its sealed reflexive die roll")
    if effect["amount"] == 0:
        return None
    return {key: host._semantic_value(value, item) for key, value in effect.items() if key != CHILD_FIELD}
