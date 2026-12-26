from __future__ import annotations

"""Closed stack-spell exile descriptors and validation extracted from public_zone_moves."""

from dataclasses import dataclass
from enum import Enum
from typing import Mapping

STACK_SPELL_EXILE_FIELD = "stack_spell_exile"


class StackSpellExileScope(str, Enum):
    SELECTED = "selected_spells"
    TARGET_PLOT = "target_spell_then_plot"
    OTHER_SPELLS_AND_ABILITIES = "other_spells_then_all_abilities"


@dataclass(frozen=True, slots=True)
class StackSpellExileSpec:
    scope: StackSpellExileScope
    schema_version: int = 1

    def __post_init__(self):
        expected_version = 2 if self.scope is StackSpellExileScope.TARGET_PLOT else 1
        if (
            type(self.schema_version) is not int
            or self.schema_version != expected_version
            or not isinstance(self.scope, StackSpellExileScope)
        ):
            raise ValueError("Stack exile requires the exact spell scope")

    def to_dict(self):
        return {"schema_version": self.schema_version, "scope": self.scope.value}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, Mapping) or set(data) != {"schema_version", "scope"}:
            raise ValueError("Stack exile descriptor fields are closed")
        return cls(StackSpellExileScope(data["scope"]), data["schema_version"])

    @property
    def target_schema(self):
        if self.scope is StackSpellExileScope.TARGET_PLOT:
            return {"zones": ["stack"], "categories": ["spell"], "count": 1}
        if self.scope is not StackSpellExileScope.SELECTED:
            return None
        from .target_cardinality import AnnouncedTargetCardinality

        return {
            "zones": ["stack"],
            "categories": ["spell"],
            "source_exclusion": True,
            "count_parameter": AnnouncedTargetCardinality("up_to", "any_number", schema_version=2).to_dict(),
        }

    def effect(self):
        fields = {"op": "exile", STACK_SPELL_EXILE_FIELD: self.to_dict()}
        if self.scope in {StackSpellExileScope.SELECTED, StackSpellExileScope.TARGET_PLOT}:
            fields["stacks"] = "$targets"
        return fields

    @property
    def capability_dependencies(self):
        if self.scope is StackSpellExileScope.TARGET_PLOT:
            from .cast_lifecycles import FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID

            return (
                "zone.change.destination_replacement",
                "target.revalidate_resolution",
                "trigger.placement.apnap",
                FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            )
        if self.scope is StackSpellExileScope.SELECTED:
            from .target_cardinality import ANY_NUMBER_TARGET_CAPABILITY

            return (
                "zone.change.destination_replacement",
                "target.revalidate_resolution",
                "resolution.effect.fixed_homogeneous_target_set",
                ANY_NUMBER_TARGET_CAPABILITY,
            )
        return ("zone.change.destination_replacement", "stack.counter.effect")


def _checked_stack_spell_exile(effects, target_schema):
    from .replacement.immutable import thaw_value

    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        raise ValueError("Stack exile requires one complete effect")
    effect = thaw_value(effects[0])
    spec = StackSpellExileSpec.from_dict(effect.get(STACK_SPELL_EXILE_FIELD))
    if effect != spec.effect() or thaw_value(target_schema) != spec.target_schema:
        raise ValueError("Stack exile requires its exact source and target scope")
    return spec


def stack_spell_exile_node_capabilities(*, effects, target_schema, mechanic_ids):
    if not any(STACK_SPELL_EXILE_FIELD in effect for effect in effects):
        return ()
    try:
        return _checked_stack_spell_exile(effects, target_schema).capability_dependencies
    except (ValueError, TypeError):
        return ()


def stack_spell_exile_runtime_dependencies(program):
    from .rules.effect_shape_walkers import nested_effects

    effects = (*program.effects, *getattr(program, "handlers", ()))
    if not any(STACK_SPELL_EXILE_FIELD in effect for effect in nested_effects(effects)):
        return ()
    spec = _checked_stack_spell_exile(program.effects, program.target_schema)
    event_zone = program.event, program.active_zone
    if spec.scope is StackSpellExileScope.TARGET_PLOT:
        if (
            event_zone != ("permanent.enter.self", "battlefield")
            or not program.ability_id.startswith("trigger:")
            or getattr(program, "handlers", ())
            or program.event_condition is not None
            or program.cost_schema is not None
        ):
            raise ValueError("Plotting an exiled spell requires the exact source entry trigger")
    elif (
        event_zone != ("resolve", "stack")
        or not program.ability_id.startswith("spell:")
        or getattr(program, "handlers", ())
    ):
        raise ValueError("Stack exile requires its complete spell resolution")
    return spec.capability_dependencies


def is_closed_stack_spell_exile_program(program):
    try:
        required = stack_spell_exile_runtime_dependencies(program)
    except (ValueError, TypeError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
