from __future__ import annotations

"""Immutable placement permissions, distinct from replacements and counter maxima."""

from collections.abc import Mapping
from dataclasses import dataclass

from .counter_names import normalized_counter_name


REMOVAL_PROHIBITION_CAPABILITY = 'counter.removal.prohibition.static'
COUNTER_PROHIBITION_CAPABILITY = 'counter.placement.prohibition.static'
ATTACHED_COUNTER_PROHIBITION_DEPENDENCIES = (
    COUNTER_PROHIBITION_CAPABILITY, 'object.reference.source_attachment_information',
)
COUNTER_PROHIBITION_HANDLER = 'ability.static.counter-prohibition.v1'
COUNTER_PROHIBITION_EVENT = 'continuous'
_PERMANENT_TYPES = frozenset({'artifact', 'battle', 'creature', 'enchantment', 'land', 'planeswalker'})


class CounterPermissionError(ValueError):
    """A permission lacks the complete bounded facts needed to decide it."""


@dataclass(frozen=True, slots=True)
class CounterPlacementFact:
    subject_kind: str
    subject_id: str
    counter_name: str
    amount: int
    controller: str | None = None
    zone: str | None = None
    types: tuple[str, ...] = ()
    logical_object_id: str | None = None

    def __post_init__(self):
        if (type(self.subject_kind) is not str or self.subject_kind not in {'player', 'permanent'}
                or type(self.subject_id) is not str or not self.subject_id):
            raise CounterPermissionError('Counter placement needs a known subject')
        if type(self.amount) is not int or self.amount < 0:
            raise CounterPermissionError('Counter placement needs a nonnegative integer amount')
        if type(self.counter_name) is not str or not self.counter_name.strip():
            raise CounterPermissionError('Counter placement needs a named counter kind')
        object.__setattr__(self, 'counter_name', normalized_counter_name(self.counter_name))
        if not isinstance(self.types, tuple) or any(type(x) is not str or not x for x in self.types):
            raise CounterPermissionError('Counter placement needs typed current characteristics')
        if self.logical_object_id is not None and (type(self.logical_object_id) is not str or not self.logical_object_id):
            raise CounterPermissionError('Counter placement needs a stable object incarnation')
        if self.subject_kind == 'player':
            if self.controller is not None or self.zone is not None or self.types or self.logical_object_id is not None:
                raise CounterPermissionError('Player counter facts cannot name a permanent zone or types')
        elif type(self.zone) is not str or not self.zone:
            raise CounterPermissionError('Permanent counter facts require the represented zone')
        elif self.zone == 'battlefield' and (type(self.controller) is not str or not self.controller):
            raise CounterPermissionError('Battlefield counter facts require the current controller')


@dataclass(frozen=True, slots=True)
class FixedCounterProhibitionSpec:
    target_kind: str
    relation: str
    counter_name: str | None = None
    types_any: tuple[str, ...] = ()

    def __post_init__(self):
        if (type(self.target_kind) is not str or self.target_kind not in {'player', 'permanent'}
                or type(self.relation) is not str or self.relation not in {'any', 'you', 'opponent', 'self', 'attached', 'opponent_removal'}):
            raise CounterPermissionError('Unsupported counter prohibition domain')
        if self.relation == 'opponent_removal' and (
                self.target_kind != 'permanent' or self.types_any != () or self.counter_name != 'stun'):
            raise CounterPermissionError('Unsupported counter removal restriction')
        if (not isinstance(self.types_any, tuple)
                or any(type(x) is not str or x not in _PERMANENT_TYPES for x in self.types_any)
                or len(set(self.types_any)) != len(self.types_any)):
            raise CounterPermissionError('Counter prohibitions require a fixed public type disjunction')
        if self.target_kind == 'player' and (self.types_any or self.relation == 'self'):
            raise CounterPermissionError('Player prohibitions cannot use permanent identity or types')
        if self.relation == 'attached' and (self.target_kind != 'permanent' or self.types_any != ('creature',) or self.counter_name is not None):
            raise CounterPermissionError('The attached counter prohibition requires exactly a creature and all counters')
        if self.relation == 'self' and self.types_any:
            raise CounterPermissionError('A self-reference does not depend on retaining its printed type')
        if self.counter_name is not None:
            if type(self.counter_name) is not str or not self.counter_name.strip():
                raise CounterPermissionError('Counter prohibitions require a literal counter kind')
            object.__setattr__(self, 'counter_name', normalized_counter_name(self.counter_name))

    def to_dict(self):
        return dict(schema_version=1, target_kind=self.target_kind, relation=self.relation,
            counter_name=self.counter_name, types_any=list(self.types_any))

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping)
                or set(value) != {'schema_version', 'target_kind', 'relation', 'counter_name', 'types_any'}
                or type(value['schema_version']) is not int or value['schema_version'] != 1
                or not isinstance(value['types_any'], (list, tuple))):
            raise CounterPermissionError('Malformed counter prohibition')
        return cls(value['target_kind'], value['relation'], value['counter_name'], tuple(value['types_any']))

    def blocks(self, fact, *, source_object_id, source_controller, attached_object_id=None, attached_logical_object_id=None):
        if not isinstance(fact, CounterPlacementFact):
            raise CounterPermissionError('Counter permissions require typed placement facts')
        if any(type(x) is not str or not x for x in (source_object_id, source_controller)):
            raise CounterPermissionError('Counter permissions require a current source identity and controller')
        if fact.amount == 0 or fact.subject_kind != self.target_kind:
            return False
        if self.counter_name is not None and fact.counter_name != self.counter_name:
            return False
        if fact.subject_kind == 'permanent':
            if fact.zone != 'battlefield':
                return False
            if self.types_any and not set(self.types_any).intersection(fact.types):
                return False
            if self.relation == 'self':
                return fact.subject_id == source_object_id
            if self.relation == 'attached':
                if not attached_object_id or not attached_logical_object_id:
                    raise CounterPermissionError('Attached counter permission needs a bound creature')
                if fact.subject_id != attached_object_id:
                    return False
                if fact.logical_object_id is None:
                    raise CounterPermissionError('Attached counter permission requires the affected incarnation')
                return fact.logical_object_id == attached_logical_object_id
            controller = fact.controller
        else:
            controller = fact.subject_id
        return (self.relation == 'any' or self.relation == 'you' and controller == source_controller
            or self.relation == 'opponent' and controller != source_controller)


@dataclass(frozen=True, slots=True)
class CounterProhibitionRule:
    spec: FixedCounterProhibitionSpec
    source_object_id: str
    source_controller: str
    attached_object_id: str | None = None
    attached_logical_object_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.spec, FixedCounterProhibitionSpec):
            raise CounterPermissionError('Counter prohibition rules require a typed predicate')
        if any(type(x) is not str or not x for x in (self.source_object_id, self.source_controller)):
            raise CounterPermissionError('Counter prohibition rules require a current source')
        attached = (self.attached_object_id, self.attached_logical_object_id)
        if self.spec.relation == 'attached':
            if any(type(value) is not str or not value for value in attached):
                raise CounterPermissionError('Attached counter prohibition needs the attached object and incarnation')
        elif any(value is not None for value in attached):
            raise CounterPermissionError('Only attached counter prohibition binds an attachment')

    def to_dict(self):
        value = dict(spec=self.spec.to_dict(), source_object_id=self.source_object_id,
            source_controller=self.source_controller)
        if self.attached_object_id is not None:
            value.update(attached_object_id=self.attached_object_id,
                attached_logical_object_id=self.attached_logical_object_id)
        return value

    @classmethod
    def from_dict(cls, value):
        base = {'spec', 'source_object_id', 'source_controller'}
        if not isinstance(value, Mapping) or set(value) not in (base, base | {'attached_object_id', 'attached_logical_object_id'}):
            raise CounterPermissionError('Malformed counter prohibition source')
        spec = FixedCounterProhibitionSpec.from_dict(value['spec'])
        if (set(value) != base) != (spec.relation == 'attached'):
            raise CounterPermissionError('Counter prohibition fields do not match its attachment scope')
        return cls(spec, value['source_object_id'], value['source_controller'],
            value.get('attached_object_id'), value.get('attached_logical_object_id'))


@dataclass(frozen=True, slots=True)
class CounterPermissionSnapshot:
    rules: tuple[CounterProhibitionRule, ...] = ()

    def __post_init__(self):
        if not isinstance(self.rules, tuple) or any(not isinstance(x, CounterProhibitionRule) for x in self.rules):
            raise CounterPermissionError('Counter permissions require immutable typed rules')

    def allows(self, fact):
        if not isinstance(fact, CounterPlacementFact):
            raise CounterPermissionError('Counter permissions require typed placement facts')
        return not any(rule.spec.blocks(fact, source_object_id=rule.source_object_id,
            source_controller=rule.source_controller, attached_object_id=rule.attached_object_id,
            attached_logical_object_id=rule.attached_logical_object_id) for rule in self.rules)

    @property
    def schema_version(self):
        return 2 if any(rule.spec.relation == 'attached' for rule in self.rules) else 1

    def to_dict(self):
        return dict(schema_version=self.schema_version, rules=[rule.to_dict() for rule in self.rules])

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {'schema_version', 'rules'}
                or type(value['schema_version']) is not int or value['schema_version'] not in (1, 2)
                or not isinstance(value['rules'], (list, tuple))):
            raise CounterPermissionError('Malformed counter permission snapshot')
        snapshot = cls(tuple(CounterProhibitionRule.from_dict(rule) for rule in value['rules']))
        if snapshot.schema_version != value['schema_version']:
            raise CounterPermissionError('Counter permission snapshot version does not match its attachment rules')
        return snapshot


ALLOW_ALL_COUNTERS = CounterPermissionSnapshot()


def counter_prohibition_payload_dependencies(value, *, coverage=()):
    if not isinstance(value, Mapping):
        return ()
    dependencies = ()
    if value.get('handler_id') == COUNTER_PROHIBITION_HANDLER:
        from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, ability_fragment_from_dict
        if (set(value) != {'handler_id', 'schema_version', 'event', 'fragment'}
                or type(value['schema_version']) is not int or value['schema_version'] != 1
                or value['event'] != COUNTER_PROHIBITION_EVENT):
            raise CounterPermissionError('Malformed counter prohibition descriptor')
        spec = ability_fragment_from_dict(value['fragment'])
        if not isinstance(spec, FixedCounterProhibitionSpec):
            raise CounterPermissionError('Malformed counter prohibition descriptor')
        if CURRENT_ABILITY_FRAGMENT_COVERAGE not in coverage:
            raise CounterPermissionError('Counter prohibition requires current source-ability scope')
        dependencies = (ATTACHED_COUNTER_PROHIBITION_DEPENDENCIES if spec.relation == 'attached'
            else (COUNTER_PROHIBITION_CAPABILITY,))
        if spec.relation == 'opponent_removal':
            dependencies = (COUNTER_PROHIBITION_CAPABILITY, REMOVAL_PROHIBITION_CAPABILITY)
    if value.get('op') == 'set' and value.get('field') == '_counter_permissions':
        snapshot = CounterPermissionSnapshot.from_dict(value.get('value'))
        dependencies = (ATTACHED_COUNTER_PROHIBITION_DEPENDENCIES if snapshot.schema_version == 2
            else (COUNTER_PROHIBITION_CAPABILITY,))
    return dependencies
