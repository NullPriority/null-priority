from __future__ import annotations

"""Immutable CR610.3 source-departure bindings and read-only return selection.

These values do not register a trigger, move an object, or grant gameplay trust.
Conditional zone changes require their canonical movement coordinator.
"""

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .continuous_effect_model import ContinuousObjectIdentity
from .linked_exile_return_model import ExiledObjectIdentity, SelectedConditionalExileScope

CONDITIONAL_EXILE_BINDINGS = 'conditional_exile_bindings'
OWNER_HAND_RETURN_VERSION = 3


@dataclass(frozen=True, slots=True)
class ConditionalExileBinding:
    binding_id: str
    source: ContinuousObjectIdentity
    objects: tuple[ExiledObjectIdentity, ...]
    schema_version: int = 1
    linked_scope: SelectedConditionalExileScope | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (1, 2, OWNER_HAND_RETURN_VERSION):
            raise ValueError('Unsupported conditional exile binding schema')
        expected_scope = SelectedConditionalExileScope.OTHER_NONTOKEN_CREATURES if self.schema_version == 2 else None
        if self.linked_scope is not expected_scope:
            raise ValueError('Conditional exile linked scope does not match its version')
        if type(self.binding_id) is not str or not self.binding_id:
            raise ValueError('Conditional exile binding requires an instruction identity')
        if expected_scope is not None and not self.binding_id.endswith(':' + expected_scope.binding_id):
            raise ValueError('Conditional exile linkage requires its exact selected instruction identity')
        if self.schema_version == OWNER_HAND_RETURN_VERSION:
            from .linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR

            if not self.binding_id.endswith(':' + OPPOSING_HAND_CREATURE_EXILE_PAIR):
                raise ValueError('Conditional hand return requires its original paired exile family')
        if not isinstance(self.source, ContinuousObjectIdentity):
            raise ValueError('Conditional exile requires the original source incarnation')
        if not isinstance(self.objects, tuple) or not self.objects or any(
            not isinstance(value, ExiledObjectIdentity) for value in self.objects):
            raise ValueError('Conditional exile requires actual exiled incarnations')
        if len({value.object_id for value in self.objects}) != len(self.objects):
            raise ValueError('Conditional exile objects must be distinct')

    def to_dict(self) -> dict[str, Any]:
        return {'schema_version': self.schema_version, 'binding_id': self.binding_id,
            'source': self.source.to_dict(), 'objects': [value.to_dict() for value in self.objects],
            **({'linked_scope': self.linked_scope.value} if self.linked_scope is not None else {})}

    @property
    def return_destination(self) -> str:
        return 'hand' if self.schema_version == OWNER_HAND_RETURN_VERSION else 'battlefield'

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> 'ConditionalExileBinding':
        fields = {'schema_version', 'binding_id', 'source', 'objects'}
        if isinstance(value, Mapping) and value.get('schema_version') == 2:
            fields.add('linked_scope')
        if not isinstance(value, Mapping) or set(value) != fields:
            raise ValueError('Conditional exile binding has a closed schema')
        objects = value['objects']
        if not isinstance(objects, (list, tuple)):
            raise ValueError('Conditional exile objects must be an array')
        return cls(schema_version=value['schema_version'], binding_id=value['binding_id'],
            source=ContinuousObjectIdentity.from_dict(value['source']),
            objects=tuple(ExiledObjectIdentity.from_dict(item) for item in objects),
            linked_scope=SelectedConditionalExileScope(value['linked_scope']) if 'linked_scope' in value else None)


def conditional_source_remains(source: ContinuousObjectIdentity, cards: Mapping[str, Any]) -> bool:
    """Control changes, lost abilities and phasing do not satisfy departure."""
    card = cards.get(source.object_id)
    return bool(card is not None and card.zone == 'battlefield'
        and card.logical_object_id == source.logical_object_id)


def source_conditional_bindings(card: Any) -> tuple[ConditionalExileBinding, ...]:
    """Decode the noncopiable instructions owned by this source incarnation."""
    raw = card.annotations.get(CONDITIONAL_EXILE_BINDINGS, ())
    if not isinstance(raw, (list, tuple)):
        raise ValueError('Conditional source bindings must be an array')
    result = tuple(ConditionalExileBinding.from_dict(value) for value in raw)
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    if any(value.source != identity for value in result):
        raise ValueError('Conditional source bindings belong to another incarnation')
    if len({value.binding_id for value in result}) != len(result):
        raise ValueError('Conditional source instruction identities must be distinct')
    return result


def conditional_return_objects(binding: ConditionalExileBinding, cards: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(card for identity in binding.objects for card in (cards.get(identity.object_id),)
        if identity.matches_exiled_card(card))


def current_source_linked_exile_count(source, cards) -> int:
    if source.zone != 'battlefield':
        return 0
    scope = SelectedConditionalExileScope.OTHER_NONTOKEN_CREATURES
    return len({
        card.logical_object_id
        for binding in source_conditional_bindings(source)
        if binding.linked_scope is scope
        for card in conditional_return_objects(binding, cards)
    })


def conditional_departure_return_objects(
    bindings: Sequence[ConditionalExileBinding],
    departed_sources: Sequence[ContinuousObjectIdentity],
    cards: Mapping[str, Any],
) -> tuple[Any, ...]:
    """Collect one simultaneous return set for simultaneous specified events."""
    if any(not isinstance(value, ConditionalExileBinding) for value in bindings) or any(
        not isinstance(value, ContinuousObjectIdentity) for value in departed_sources):
        raise ValueError('Conditional return collection requires typed bindings and departures')
    departed = set(departed_sources)
    selected = {}
    for binding in bindings:
        if binding.source in departed:
            for card in conditional_return_objects(binding, cards):
                selected.setdefault(card.object_id, card)
    return tuple(selected.values())


def conditional_departure_destinations(bindings, departed_sources):
    """Index by exile stay. The same physical card can leave and be exiled again."""
    binding_list = tuple(bindings)
    departed_list = tuple(departed_sources)
    if (any(not isinstance(value, ConditionalExileBinding) for value in binding_list)
            or any(not isinstance(value, ContinuousObjectIdentity) for value in departed_list)):
        raise ValueError("Conditional return collection requires typed bindings and departures")
    destinations = {}
    departed = set(departed_list)
    if len(departed) != len(departed_list):
        raise ValueError("Conditional return repeated a departure")
    instructions = set()
    for binding in binding_list:
        if binding.source not in departed:
            continue
        instruction = (binding.source, binding.binding_id)
        if instruction in instructions:
            raise ValueError("Conditional return repeated an instruction")
        instructions.add(instruction)
        for identity in binding.objects:
            key = (identity.object_id, identity.logical_object_id)
            if key in destinations:
                raise ValueError("Conditional return has overlapping exile instructions")
            destinations[key] = binding.return_destination
    return destinations
