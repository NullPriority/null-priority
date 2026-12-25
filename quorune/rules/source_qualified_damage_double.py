"""Adapter for the native damage-quantity qualifier and established replacement registry."""

from dataclasses import dataclass

from ..native_rules import native
SourceQualifiedDamageDouble = native.SourceQualifiedDamageDouble


HANDLER = "replacement.damage.source_qualified_double.v1"
CAPABILITY = "damage.replacement.source_qualified_double"


@dataclass(frozen=True, slots=True)
class SourceQualifiedDamageDoubleHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = "replacement.damage.quantity"
    event: str = "damage"
    rule_references: tuple[str, ...] = ("120.4b", "614.1", "614.5", "616.1")
    capability_dependencies: tuple[str, ...] = (CAPABILITY, "damage.replacement.static_quantity")

    def validate(self, descriptor):
        return SourceQualifiedDamageDouble.validate(descriptor)

    def lower(self, descriptor, context):
        return SourceQualifiedDamageDouble.lower(descriptor, context)


def source_qualified_double_template(normalized):
    return SourceQualifiedDamageDouble.compile(normalized)


def requires_committed_entry_incarnations(descriptor):
    return SourceQualifiedDamageDouble.requires_entry(descriptor)


def requires_counter_source_ids(descriptor):
    return SourceQualifiedDamageDouble.requires_counters(descriptor)


def requires_chosen_subtype(descriptor):
    return SourceQualifiedDamageDouble.requires_chosen_subtype(descriptor)


def required_counter_type(descriptor):
    return SourceQualifiedDamageDouble.counter_type(descriptor)


def current_committed_entry_incarnations(state):
    return SourceQualifiedDamageDouble.entry_ids(state)


def current_counter_source_ids(state, controller, counter_type=None):
    return SourceQualifiedDamageDouble.counter_ids(state, controller, counter_type)


def current_replacement_chosen_subtype(source):
    return SourceQualifiedDamageDouble.chosen(source)
