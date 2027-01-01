from __future__ import annotations

"""One fixed instant/sorcery stack-copy instruction with optional new targets."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING
from .native_rules import native as _native_codecs


if TYPE_CHECKING:
    from .ability_fragments import GrantedTriggeredAbilitySpec


STACK_SPELL_COPY_CAPABILITY = 'stack.copy.fixed_instant_or_sorcery'
STACK_SPELL_COPY_MECHANIC = 'fixed-stack-spell-copy'
QUALIFIED_STACK_COPY_CAPABILITY = 'stack.copy.fixed_qualified_target'
QUALIFIED_STACK_COPY_MECHANIC = 'fixed-qualified-stack-copy'
FIXED_PERMANENT_SPELL_COPY_COUNT_FIELD = 'fixed_copy_count'
COPYABLE_STACK_ITEM_PREDICATE = "instant_sorcery_or_activated_triggered_ability"
_MIXED_STACK_COPY = "instant_sorcery_or_ability"


@dataclass(frozen=True, slots=True)
class FixedStackSpellCopySpec:
    controlled_only: bool = False
    schema_version: int = 1

    def __post_init__(self):
        if type(self.controlled_only) is not bool or type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError('Fixed spell copy requires a closed current-controller scope')

    def to_dict(self):
        return {'schema_version': self.schema_version, 'controlled_only': self.controlled_only}

    @classmethod
    def from_dict(cls, value):
        fields = _native_codecs.decode_fixed_stack_spell_copy_spec(value)
        if fields is None:
            raise ValueError('Fixed spell-copy declaration fields are closed')
        return cls(**fields)

    @property
    def effects(self):
        return ({'op': 'copy_stack_item', 'stack': '$target.0'},)

    @property
    def target_schema(self):
        return {'zones': ['stack'], 'categories': ['spell'], 'source_exclusion': True, 'count': 1,
            'types_any': ['instant', 'sorcery'], **({'controller_relation': 'you'} if self.controlled_only else {})}

    @property
    def mechanics(self):
        return (STACK_SPELL_COPY_MECHANIC, 'cr-115-targets')


def opposing_spell_pair():
    """Two sequential copy instructions share the original announced target."""
    spec = FixedStackSpellCopySpec()
    schema = {**spec.target_schema, "controller_relation": "opposing_controller"}
    return (*spec.effects, *spec.effects), schema, spec.mechanics


@dataclass(frozen=True, slots=True)
class FixedQualifiedStackCopySpec:
    """A separate closed kind preserves the historical spell-copy declaration."""

    target_kind: str
    source_filter: str | None = None
    schema_version: int = 1
    copy_count: int = 1
    spell_type: str | None = None

    def __post_init__(self):
        artifact = self.target_kind == "permanent_spell" and self.spell_type == "artifact"
        if (type(self.schema_version) is not int or self.schema_version not in (1, 2, 3, 4)
                or (self.schema_version == 4) != artifact
                or self.spell_type is not None and not artifact
                or type(self.target_kind) is not str
                or self.target_kind not in {
                    'permanent_spell', 'controlled_spell', 'activated_or_triggered_ability',
                    'triggered_ability', _MIXED_STACK_COPY,
                }
                or (self.schema_version == 3) != (self.target_kind == _MIXED_STACK_COPY)
                or self.source_filter is not None and type(self.source_filter) is not str
                or self.source_filter not in {None, 'artifact', 'colorless', 'enchantment', 'legendary_noncommander'}
                or self.source_filter is not None and self.target_kind != 'activated_or_triggered_ability'):
            raise ValueError("Qualified stack copies require one represented target kind and version")
        if (type(self.copy_count) is not int
                or self.schema_version in (1, 3, 4) and self.copy_count != 1
                or self.schema_version == 2 and (self.target_kind != 'permanent_spell' or self.copy_count != 3)):
            raise ValueError('Only the controlled permanent spell recipe has a distinct three-copy count')

    def to_dict(self):
        return {'kind': 'fixed_qualified_stack_copy', 'schema_version': self.schema_version,
            'target_kind': self.target_kind, 'source_filter': self.source_filter,
            **({'spell_type': self.spell_type} if self.schema_version == 4 else {}),
            **({'copy_count': self.copy_count} if self.schema_version == 2 else {})}

    @classmethod
    def from_dict(cls, value):
        fields = {'kind', 'schema_version', 'target_kind', 'source_filter'}
        if isinstance(value, Mapping) and value.get('schema_version') == 2:
            fields.add('copy_count')
        if isinstance(value, Mapping) and value.get("schema_version") == 4:
            fields.add("spell_type")
        if not isinstance(value, Mapping) or set(value) != fields or value.get('kind') != 'fixed_qualified_stack_copy':
            raise ValueError('Qualified stack copy fields are closed')
        return cls(value['target_kind'], value['source_filter'], value['schema_version'],
                   value.get('copy_count', 1), value.get('spell_type'))

    @property
    def effects(self):
        return ({'op': 'copy_stack_item', 'stack': '$target.0',
            **({'retain_targets_only': True} if self.target_kind == 'permanent_spell' else {}),
            **({FIXED_PERMANENT_SPELL_COPY_COUNT_FIELD: self.copy_count} if self.schema_version == 2 else {})},)

    @property
    def target_schema(self):
        if self.target_kind == _MIXED_STACK_COPY:
            return {
                "zones": ["stack"], "categories": ["spell", "ability"], "source_exclusion": True,
                "count": 1, "predicate": COPYABLE_STACK_ITEM_PREDICATE,
            }
        schema = {'zones': ['stack'], 'categories': ['spell' if self.target_kind in {'permanent_spell', 'controlled_spell'} else 'ability'],
            'source_exclusion': True, 'count': 1, 'controller_relation': 'you'}
        if self.target_kind == 'permanent_spell':
            schema['types_any'] = (['artifact'] if self.schema_version == 4 else
                                   ['artifact', 'battle', 'creature', 'enchantment', 'land', 'planeswalker'])
        elif self.target_kind == 'controlled_spell':
            pass
        elif self.target_kind == 'triggered_ability':
            schema['predicate'] = 'triggered_ability'
        else:
            from .ability_source_information import (
                DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER, ENCHANTMENT_ABILITY_SOURCE_FILTER,
            )

            schema['predicate'] = {
                'artifact': 'artifact_ability_source',
                'colorless': 'colorless_ability_source',
                'enchantment': ENCHANTMENT_ABILITY_SOURCE_FILTER,
                'legendary_noncommander': DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER,
                None: 'activated_or_triggered_ability',
            }[self.source_filter]
        return schema

    @property
    def mechanics(self):
        return ('cr-115-targets',)


def mixed_stack_copy_spec() -> FixedQualifiedStackCopySpec:
    return FixedQualifiedStackCopySpec(_MIXED_STACK_COPY, schema_version=3)


def qualified_stack_copy_specs():
    return (FixedQualifiedStackCopySpec('permanent_spell'), FixedQualifiedStackCopySpec('controlled_spell'),
        FixedQualifiedStackCopySpec('triggered_ability'),
        FixedQualifiedStackCopySpec('permanent_spell', schema_version=4, spell_type="artifact"),
        mixed_stack_copy_spec(),
        *(FixedQualifiedStackCopySpec('activated_or_triggered_ability', source) for source in (None, 'artifact', 'colorless', 'enchantment', 'legendary_noncommander')))



EXILE_CAST_COPY_CAPABILITY = "stack.copy.exile_cast_permanent_grant"
PERMANENT_SPELL_COPY_FIELD = "permanent_spell_copy"
PERMANENT_SPELL_COPY_CAPABILITY = "stack.copy.permanent_spell.fixed_exception"


@dataclass(frozen=True, slots=True)
class PermanentSpellCopySpec:
    """One printed characteristic exception on a committed spell copy."""

    kind: str
    schema_version: int = 1
    grant: GrantedTriggeredAbilitySpec | None = None

    def __post_init__(self) -> None:
        if self.kind == "exile_cast_grant":
            from .ability_fragments import GrantedTriggeredAbilitySpec

            if (type(self.schema_version) is not int or self.schema_version != 2
                    or not isinstance(self.grant, GrantedTriggeredAbilitySpec)
                    or self.grant.schema_version != 1 or self.grant.event != "step.begin"):
                raise ValueError("An exile-cast copy requires the exact recurring triggered grant")
            return
        if self.kind == "second_cast_nonlegendary":
            if type(self.schema_version) is not int or self.schema_version != 3 or self.grant is not None:
                raise ValueError("A second-cast copy requires the exact nonlegendary spell exception")
            return
        if (
            type(self.kind) is not str or self.kind not in {"nonlegendary", "artifact"}
            or type(self.schema_version) is not int or self.schema_version != 1 or self.grant is not None
        ):
            raise ValueError("Permanent spell copy requires a closed characteristic exception")

    def to_dict(self):
        return {"schema_version": self.schema_version, "kind": self.kind,
                **({"grant": self.grant.to_dict()} if self.grant is not None else {})}

    @classmethod
    def from_dict(cls, value):
        if isinstance(value, Mapping) and set(value) == {"schema_version", "kind", "grant"}:
            from .ability_fragments import GrantedTriggeredAbilitySpec

            return cls(value["kind"], value["schema_version"], GrantedTriggeredAbilitySpec.from_dict(value["grant"]))
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "kind"}:
            raise ValueError("Permanent spell copy exception fields are closed")
        return cls(value["kind"], value["schema_version"])

    @property
    def target_schema(self):
        if self.kind != "nonlegendary":
            return None
        return {**FixedQualifiedStackCopySpec("permanent_spell").target_schema, "types_any": ["creature"]}

    @property
    def effects(self):
        if self.kind in {"artifact", "exile_cast_grant", "second_cast_nonlegendary"}:
            from .event_spell_copy_model import event_spell_copy_effect

            effect = event_spell_copy_effect(retain_targets_only=self.kind == "artifact")
        else:
            effect = {"op": "copy_stack_item", "stack": "$target.0", "retain_targets_only": True}
        return ({**effect, PERMANENT_SPELL_COPY_FIELD: self.to_dict()},)


def beast_or_bird_creature_cast_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"any": [
            {"field": "subtypes", "op": "contains_any", "value": ["beast"]},
            {"field": "subtypes", "op": "contains_any", "value": ["bird"]},
        ]},
    ]}
