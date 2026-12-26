"""Two exact Saga-related return alternatives on a source-death modal trigger."""
from collections.abc import Mapping
from dataclasses import replace

from ..native_rules import native
native_saga_optional_death_source = native.native_saga_optional_death_source
native_saga_optional_return_mode = native.native_saga_optional_return_mode
c10_saga_return_schema = native.c10_saga_return_schema
c10_saga_return_effect = native.c10_saga_return_effect
c10_saga_return_template = native.c10_saga_return_template
c10_saga_return_node_dependencies = native.c10_saga_return_node_dependencies
c10_saga_return_schema_matches = native.c10_saga_return_schema_matches
c10_saga_return_runtime = native.c10_saga_return_runtime
c10_saga_return_bind_scope = native.c10_saga_return_bind_scope
from ..replacement.immutable import FrozenMap
from ..target_forms import TargetCharacteristicForm

CAPABILITY='choice.modal.source_death_saga_return_optional'
MECHANIC='optional-death-saga-return'
FIELD='optional_saga_death_modes_version'
DEPENDENCIES=(CAPABILITY,'trigger.event.normalized_zone_change','trigger.effect.fixed_event',
    'trigger.placement.apnap','target.revalidate_resolution','zone.change.destination_replacement')


def schema(mode):
    return c10_saga_return_schema(mode, TargetCharacteristicForm)


def effect(mode):
    return c10_saga_return_effect(mode)


def template(text):
    return c10_saga_return_template(text, native_saga_optional_return_mode, effect, schema, MECHANIC)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    return c10_saga_return_node_dependencies(effects, target_schema, mechanic_ids, MECHANIC,
        FrozenMap, effect, schema, DEPENDENCIES)


def matches_schema(value):
    return c10_saga_return_schema_matches(value, Mapping, FIELD, FrozenMap, schema, effect, MECHANIC)


def bind_optional_saga_death_scope(modal, card_name):
    from .source_references import SourceReferenceSpec

    return c10_saga_return_bind_scope(modal, card_name, native_saga_optional_death_source,
        SourceReferenceSpec, FIELD, matches_schema, replace)


def runtime_dependencies(program):
    return c10_saga_return_runtime(program, CAPABILITY, FIELD, Mapping, matches_schema, DEPENDENCIES)
