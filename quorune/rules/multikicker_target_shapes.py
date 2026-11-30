"""One exact distinct target group from a source-linked Multikicker declaration."""

from collections.abc import Mapping

from ..multikicker_model import MULTIKICKER_CAPABILITY, MULTIKICKER_FIELD, FixedManaMultikickerSpec, validate_multikicker_fact
from ..replacement.immutable import FrozenMap
from ..target_cardinality import AnnouncedTargetCardinality, bind_announced_target_schema, resolve_selected_target_count, selected_target_count_descriptor
from .effect_shape_walkers import contains_nested_key


TARGET_FIELD = "multikicker_target_cost"
RESULT_FIELD = "multikicker_target_spell_version"
CAPABILITY = "target.cardinality.multikicker_distinct"
DAMAGE = "damage_fixed_set"
COUNTERS = "place_counters_on_targets"

_COMMON = (CAPABILITY, MULTIKICKER_CAPABILITY, "target.revalidate_resolution")
_DAMAGE = (
    "damage.batch.fixed_set", "damage.amount.positive", "damage.result.player_life",
    "damage.result.multitype_permanent", "damage.source.stack_current_or_lki",
)
_COUNTERS = ("counter.producer.fixed_permanent_target_set_effect", "counter.placement.quantity_replacement")
_TARGETS = {
    DAMAGE: {"zones": ["player", "battlefield"], "categories": ["player", "permanent"], "predicate": "damageable"},
    COUNTERS: {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"]},
}


def instruction(operation):
    return {"op": operation, "source": "$source", RESULT_FIELD: 1}


def target_schema(operation, cost):
    return {**_TARGETS[operation], TARGET_FIELD: cost.to_dict()}


def node_dependencies(effects, schema):
    if (len(effects) != 1 or not isinstance(schema, Mapping)
            or TARGET_FIELD not in schema or not isinstance(effects[0], Mapping)):
        return ()
    effect = effects[0]
    operation = effect.get("op")
    if (operation not in _TARGETS or type(effect.get(RESULT_FIELD)) is not int
            or effect != instruction(operation)):
        return ()
    spec = FixedManaMultikickerSpec.from_dict(schema[TARGET_FIELD])
    if FrozenMap(schema) != FrozenMap(target_schema(operation, spec)):
        return ()
    return (*_COMMON, *(_DAMAGE if operation == DAMAGE else _COUNTERS))


def program_dependencies(program):
    effects = tuple(getattr(program, "effects", ()))
    schema = getattr(program, "target_schema", None)
    if (not (isinstance(schema, Mapping) and TARGET_FIELD in schema)
            and not contains_nested_key((effects, getattr(program, "handlers", ())), RESULT_FIELD)
            and CAPABILITY not in getattr(program, "capability_dependencies", ())):
        return ()
    required = node_dependencies(effects, schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.cost_schema is not None
            or program.handlers or program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError("Multikicker targets require one closed original spell result")
    return required


def is_closed_program(program):
    try:
        required = program_dependencies(program)
    except (ValueError, TypeError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def target_count(schema, option):
    raw = option.get(MULTIKICKER_FIELD)
    if raw is None:
        return 1
    cost = FixedManaMultikickerSpec.from_dict(schema[TARGET_FIELD])
    payment = validate_multikicker_fact(raw)
    if cost.payment_fact(payment["count"]) != payment:
        raise ValueError("Multikicker targets lost their source-pinned payment")
    return 1 + payment["count"]


def bound_target_schema(schema, count):
    return bind_announced_target_schema({
        **{key: value for key, value in schema.items() if key != TARGET_FIELD},
        "count_parameter": AnnouncedTargetCardinality().to_dict(),
    }, count)


def bind_result(host, value, item):
    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"spell", "spell_copy"} or program is None or not is_closed_program(program)
            or not host.semantic_program_is_current_trusted(program) or value != program.effects[0]
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True):
        raise ValueError("Multikicker results require the original admitted spell and revalidated targets")
    count = target_count(program.target_schema, item.context)
    actual = resolve_selected_target_count(selected_target_count_descriptor(), item)
    amount = item.x_value
    if (actual != count or len(item.targets) != count
            or type(amount) is not int or amount < 0):
        raise ValueError("Multikicker results lost their exact original target count or announced X")
    if value["op"] == DAMAGE:
        from .loyalty_damage import bind_uniform_announced_target_damage

        return bind_uniform_announced_target_damage(host, item, maximum_targets=count)
    return {
        "op": COUNTERS, "source": "$source", "cards": [ref for ref in item.targets if ref is not None],
        "maximum_targets": count, "counter": "+1/+1", "amount": amount,
    }
