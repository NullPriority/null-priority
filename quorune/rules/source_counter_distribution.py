"""Closed envelopes for source transfers and life-gain-bounded counter placements."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .cumulative_object_upkeep import CONTROLLER_UPKEEP


SOURCE_COUNTER_DISTRIBUTION_OPERATION = "offer_source_counter_distribution"
SOURCE_COUNTER_DISTRIBUTION_CAPABILITY = "counter.producer.source_upkeep_distribution"
SOURCE_COUNTER_TRANSFER_CAPABILITY = "counter.producer.source_upkeep_targeted_transfer"
SOURCE_COUNTER_DISTRIBUTION_MECHANICS = ("cr-122-counters",)
SOURCE_COUNTER_TRANSFER_MECHANICS = (*SOURCE_COUNTER_DISTRIBUTION_MECHANICS, "cr-115-targets")
SOURCE_COUNTER_DISTRIBUTION_REQUIREMENTS = (
    SOURCE_COUNTER_DISTRIBUTION_CAPABILITY,
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def source_counter_distribution_effect():
    return {
        "op": SOURCE_COUNTER_DISTRIBUTION_OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "source": "$source.zone_object",
    }


def source_counter_transfer_effect():
    return {**source_counter_distribution_effect(), "schema_version": 2, "target": "$target.0"}


def source_counter_transfer_target_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
        "count": 1, "source_exclusion": True,
    }


def uses_source_counter_distribution(effect):
    return effect.get("op") == SOURCE_COUNTER_DISTRIBUTION_OPERATION


def source_counter_distribution_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema):
    if len(effects) != 1 or cost_schema is not None:
        return ()
    effect, = effects
    if type(effect.get("schema_version")) is not int:
        return ()
    if (target_schema is None and dict(effect) == source_counter_distribution_effect()
            and set(SOURCE_COUNTER_DISTRIBUTION_MECHANICS).issubset(mechanic_ids)):
        return SOURCE_COUNTER_DISTRIBUTION_REQUIREMENTS
    if (dict(effect) == source_counter_transfer_effect() and isinstance(target_schema, Mapping)
            and type(target_schema.get("count")) is int and target_schema.get("source_exclusion") is True
            and FrozenMap(target_schema) == FrozenMap(source_counter_transfer_target_schema())
            and set(SOURCE_COUNTER_TRANSFER_MECHANICS).issubset(mechanic_ids)):
        return (*SOURCE_COUNTER_DISTRIBUTION_REQUIREMENTS, SOURCE_COUNTER_TRANSFER_CAPABILITY,
                "target.revalidate_resolution")
    return ()


def source_counter_distribution_program_dependencies(program, *, marked):
    effects = tuple(program.effects)
    if (effects != marked or len(marked) != 1 or program.handlers
            or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(CONTROLLER_UPKEEP)):
        raise ValueError("Source counter distribution requires its original controller upkeep")
    required = source_counter_distribution_node_capabilities(
        effects=effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        cost_schema=program.cost_schema,
    )
    if not required:
        raise ValueError("Source counter distribution requires its complete instruction and recipient scope")
    return required


LIFE_GAINED_COUNTER_CAPABILITY = "trigger.end_step.intervening_if_life_gained_distribute_counters"
LIFE_GAINED_COUNTER_MECHANICS = ("cr-122-counters", "cr-115-targets", "quantified-counter-target-set")
LIFE_GAINED_COUNTER_KIND = "life_gained_counter_shares"
LIFE_GAINED_COUNTER_REQUIREMENTS = (
    LIFE_GAINED_COUNTER_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
    "trigger.condition.fixed_public_state", "condition.history.fixed_public_query",
    "counter.placement.quantity_replacement", "counter.producer.fixed_effect",
    "counter.producer.quantified_target_set", "counter.producer.fixed_permanent_target_set_effect",
    "target.revalidate_resolution",
)


def life_gained_counter_schema(total=None):
    from ..announced_counter_allocation import COUNTER_ALLOCATION_FIELD

    if total is not None and (type(total) is not int or not 1 <= total <= 0x7fffffff):
        raise ValueError("Counter distribution requires a positive committed life gain")
    # The unbound program cannot select any recipients until placement supplies the limit.
    return {
        "groups": [{"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
                    "exclude_source_incarnation": True, "min": 0, "max": total or 0}],
        COUNTER_ALLOCATION_FIELD: {"schema_version": 3, "total": total, "up_to": True},
    }


def life_gained_counter_effect():
    return {
        "op": "place_counters_on_targets", "schema_version": 2, "cards": "$targets",
        "source": "$source", "counter": "+1/+1", "maximum_targets": 0,
        "amount": {"kind": LIFE_GAINED_COUNTER_KIND, "schema_version": 1},
    }


def uses_life_gained_counter_amount(effect):
    amount = effect.get("amount") if isinstance(effect, Mapping) else None
    return isinstance(amount, Mapping) and amount.get("kind") == LIFE_GAINED_COUNTER_KIND


def validate_life_gained_counter_effect(effect):
    if (not isinstance(effect, Mapping) or FrozenMap(effect) != FrozenMap(life_gained_counter_effect())
            or type(effect["schema_version"]) is not int or type(effect["maximum_targets"]) is not int
            or type(effect["amount"]["schema_version"]) is not int):
        raise ValueError("Life gained requires the original counter placement instruction")


def validate_life_gained_counter_schema(schema, total=None):
    from ..announced_counter_allocation import COUNTER_ALLOCATION_FIELD

    if (not isinstance(schema, Mapping) or FrozenMap(schema) != FrozenMap(life_gained_counter_schema(total))
            or any(type(schema["groups"][0][key]) is not int for key in ("min", "max"))
            or schema["groups"][0]["exclude_source_incarnation"] is not True
            or type(schema[COUNTER_ALLOCATION_FIELD]["schema_version"]) is not int
            or schema[COUNTER_ALLOCATION_FIELD]["up_to"] is not True):
        raise ValueError("Life gained requires other distinct creature targets and an optional allocation")


def life_gained_counter_node_capabilities(effects, target_schema, mechanic_ids):
    if len(effects) != 1 or not set(LIFE_GAINED_COUNTER_MECHANICS).issubset(mechanic_ids):
        return ()
    try:
        validate_life_gained_counter_effect(effects[0])
        validate_life_gained_counter_schema(target_schema)
    except (KeyError, TypeError, ValueError):
        return ()
    return LIFE_GAINED_COUNTER_REQUIREMENTS


def life_gained_counter_program_dependencies(program):
    from ..announced_counter_allocation import COUNTER_ALLOCATION_FIELD
    from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
    from .life_gained_target_reanimation import end_step_life_gained_condition

    schema = program.target_schema
    allocation = schema.get(COUNTER_ALLOCATION_FIELD) if isinstance(schema, Mapping) else None
    if (LIFE_GAINED_COUNTER_CAPABILITY not in program.capability_dependencies
            and not any(uses_life_gained_counter_amount(effect) for effect in program.effects)
            and not (isinstance(allocation, Mapping) and allocation.get("schema_version") == 3)):
        return ()
    required = life_gained_counter_node_capabilities(program.effects, schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or FIXED_PUBLIC_STATE_INTERVENING_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(end_step_life_gained_condition(each=True))):
        raise ValueError("Life-gain distribution requires its original intervening condition at each end step")
    return required
