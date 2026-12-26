"""Python descriptor adapter for the native public source-counter cast family."""
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import freeze_value, thaw_value
from .effect_shape_walkers import contains_nested_key

from ..native_rules import native
CAPABILITY = native.SOURCE_COUNTER_CAST_CAPABILITY
SOURCE_COUNTER_CAST_EVENT_CAPABILITY = native.SOURCE_COUNTER_CAST_EVENT_CAPABILITY
decode_source_counter_cast = native.decode_source_counter_cast
source_counter_cast_matches = native.source_counter_cast_matches
_equal_runtime_dependencies = native.source_counter_cast_runtime_dependencies
native_source_threshold_cast_matches = native.native_source_threshold_cast_matches
native_source_threshold_receipt = native.native_source_threshold_receipt
native_validate_source_threshold_program = native.native_validate_source_threshold_program
validate_source_counter_cast = native.validate_source_counter_cast
wire_source_counter_cast = native.wire_source_counter_cast


@dataclass(frozen=True, slots=True)
class SourceCounterCastValueSpec:
    counter_name: str
    schema_version: int = 1

    def __post_init__(self):
        validate_source_counter_cast(self.counter_name, self.schema_version)

    def condition(self):
        return wire_source_counter_cast(self.counter_name)

    @classmethod
    def from_condition(cls, value):
        return cls(*decode_source_counter_cast(value))

    @property
    def capabilities(self):
        return CAPABILITY, SOURCE_COUNTER_CAST_EVENT_CAPABILITY

    def matches(self, source, context):
        return source_counter_cast_matches(self.counter_name, source, context)


SOURCE_THRESHOLD_CAST_FIELD = "source_threshold_cast_counter"
SOURCE_THRESHOLD_CAST_CAPABILITY = "trigger.condition.source_cast_counter_below"
SOURCE_THRESHOLD_CAST_TEMPLATE = "source-pinned-colored-cast-counter-threshold-v1"
SOURCE_THRESHOLD_CAST_COVERAGE = (CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", SOURCE_THRESHOLD_CAST_TEMPLATE)
SOURCE_THRESHOLD_CAST_DEPENDENCIES = (
    SOURCE_THRESHOLD_CAST_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "counter.producer.fixed_effect",
)


def source_threshold_cast_holds(condition, source, context):
    return native_source_threshold_cast_matches(thaw_value(freeze_value(condition)), source, context)


def source_counter_cast_runtime_dependencies(program):
    ordinary = _equal_runtime_dependencies(program)
    if not (SOURCE_THRESHOLD_CAST_CAPABILITY in getattr(program, "capability_dependencies", ())
            or SOURCE_THRESHOLD_CAST_TEMPLATE in getattr(program, "coverage", ())
            or getattr(program, "provenance", {}).get("template_id") == SOURCE_THRESHOLD_CAST_TEMPLATE
            or contains_nested_key(program.event_condition, SOURCE_THRESHOLD_CAST_FIELD)):
        return ordinary
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or len(program.effects) != 1
            or "one_or_more_event_batch" in program.coverage
            or not set(SOURCE_THRESHOLD_CAST_COVERAGE) <= set(program.coverage)):
        raise ValueError("The source counter threshold needs its untargeted original cast and source placement")
    native_validate_source_threshold_program(thaw_value(program.event_condition), thaw_value(program.effects[0]))
    return (*ordinary, *SOURCE_THRESHOLD_CAST_DEPENDENCIES)


def source_threshold_cast_incarnation_context(source, program):
    if SOURCE_THRESHOLD_CAST_CAPABILITY not in program.capability_dependencies:
        return None
    source_counter_cast_runtime_dependencies(program)
    return native_source_threshold_receipt(source.logical_object_id, source.controller)
