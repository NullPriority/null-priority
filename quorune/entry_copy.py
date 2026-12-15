from __future__ import annotations

"""Immutable intrinsic entry-copy values beside the canonical copy model."""

from dataclasses import dataclass, replace
from typing import Any, Mapping

from .creature_subtypes import canonical_creature_subtype
from .copiable_program_source import COPIABLE_ORACLE_FIELD
from .object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from .target_numeric import TargetNumericCharacteristic, TargetNumericComparison
from .token_copy_recipes import (
    NAMED_LEGENDARY_COPY_VERSION, NAMED_LEGENDARY_RETURN_COPY_VERSION, RETAINED_LEGEND_PARTNER_VERSION,
    TokenCopyExceptionSpec,
)
from .entry_copy_predicates import EntryCopyPredicate
from .conditional_copy_model import ConditionalCopyException
from .defined_token_faces import DEFINED_TOKEN_FACES_FIELD,defined_token_current_characteristics

ENTRY_COPY_HANDLER = 'replacement.zone.entry-copy.v1'
ENTRY_COPY_QUERY_HANDLER = 'replacement.zone.entry-copy.v2'
ENTRY_COPY_CAPABILITY = 'zone.entry.fixed_copy'
ENTRY_COPY_QUERY_CAPABILITIES = (ENTRY_COPY_CAPABILITY, 'state_query.permanent.public_state_predicate')
ENTRY_COPY_VALUES_HANDLER = 'replacement.zone.entry-copy.v3'
ENTRY_COPY_VALUES_CAPABILITY = 'zone.entry.copy_value_exceptions'
ENTRY_COPY_TAPPED_HANDLER = 'replacement.zone.entry-copy.v6'
ENTRY_COPY_TAPPED_CAPABILITIES = (ENTRY_COPY_CAPABILITY, ENTRY_COPY_VALUES_CAPABILITY, 'zone.entry.tapped_state')
CONTROLLED_COPY_SHIELD_HANDLER = 'replacement.zone.entry-copy.v7'
CONTROLLED_COPY_SHIELD_CAPABILITY = 'zone.entry.copy_controlled_shield_counter'
CONTROLLED_COPY_SHIELD_CAPABILITIES = (ENTRY_COPY_CAPABILITY, CONTROLLED_COPY_SHIELD_CAPABILITY)
ANNOUNCED_X_COPY_COUNTER_HANDLER = 'replacement.zone.entry-copy.v8'
ANNOUNCED_X_COPY_COUNTER_CAPABILITY = 'zone.entry.copy_announced_x_counter'
ANNOUNCED_X_COPY_COUNTER_CAPABILITIES = (ENTRY_COPY_CAPABILITY, ANNOUNCED_X_COPY_COUNTER_CAPABILITY)
TYPE_DIRECTED_COPY_COUNTER_HANDLER = 'replacement.zone.entry-copy.v9'
TYPE_DIRECTED_COPY_COUNTER_CAPABILITY = 'zone.entry.copy_type_directed_counters'
TYPE_DIRECTED_COPY_COUNTER_CAPABILITIES = (ENTRY_COPY_CAPABILITY, TYPE_DIRECTED_COPY_COUNTER_CAPABILITY)
LEGENDARY_SNOW_COPY_HANDLER = 'replacement.zone.entry-copy.v10'
LEGENDARY_SNOW_COPY_CAPABILITY = 'zone.entry.copy_legendary_snow_creature'
LEGENDARY_SNOW_COPY_CAPABILITIES = (ENTRY_COPY_CAPABILITY, LEGENDARY_SNOW_COPY_CAPABILITY)
LEGENDARY_SNOW_EXCEPTION = TokenCopyExceptionSpec(schema_version=4, add_supertypes=('legendary', 'snow'))
CONDITIONAL_VANISHING_COPY_HANDLER = 'replacement.zone.entry-copy.v11'
CONDITIONAL_VANISHING_COPY_CAPABILITY = 'zone.entry.copy_conditional_vanishing'
CONDITIONAL_VANISHING_COPY_CAPABILITIES = (
    ENTRY_COPY_CAPABILITY, CONDITIONAL_VANISHING_COPY_CAPABILITY,
    'counter.producer.fixed_keyword_entry', 'counter.lifecycle.vanishing',
)
FACE_UP_OR_ENTRY_COPY_HANDLER = 'replacement.zone.entry-copy.v12'
FACE_UP_OR_ENTRY_COPY_CAPABILITY = 'zone.entry.or_face_up_copy'
FACE_UP_OR_ENTRY_COPY_CAPABILITIES = (ENTRY_COPY_CAPABILITY, FACE_UP_OR_ENTRY_COPY_CAPABILITY)
FACE_UP_OR_ENTRY_COPY_QUERY = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',), exclude_ref='$source.ref')
GRAVEYARD_PAIR_COPY_HANDLER = 'replacement.zone.entry-copy.v13'
GRAVEYARD_PAIR_COPY_CAPABILITY = 'zone.entry.graveyard_copy_pair'
GRAVEYARD_PAIR_COPY_CAPABILITIES = (ENTRY_COPY_CAPABILITY, GRAVEYARD_PAIR_COPY_CAPABILITY)
GRAVEYARD_PAIR_COPY_QUERY = ObjectQuerySpec(zones=('graveyard',),types_all=('creature',))
TEMPORARY_HASTE_COPY_VERSION = 15
TEMPORARY_HASTE_COPY_HANDLER = 'replacement.zone.entry-copy.v15'
TEMPORARY_HASTE_COPY_CAPABILITY = 'zone.entry.copy_until_turn_end_with_haste'
TEMPORARY_HASTE_COPY_CAPABILITIES = (
    ENTRY_COPY_CAPABILITY, ENTRY_COPY_VALUES_CAPABILITY, TEMPORARY_HASTE_COPY_CAPABILITY,
    'activation.tap_untap_cost.haste', 'combat.attack.haste',
)
TEMPORARY_HASTE_COPY_QUERY = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',))
TEMPORARY_HASTE_COPY_EXCEPTION = TokenCopyExceptionSpec(add_keywords=('Haste',))
NAMED_LEGENDARY_ENTRY_COPY_VERSION = 16
NAMED_LEGENDARY_ENTRY_COPY_HANDLER = 'replacement.zone.entry-copy.v16'
NAMED_LEGENDARY_ENTRY_COPY_CAPABILITY = 'zone.entry.copy_named_legendary_delayed_return'
NAMED_LEGENDARY_ENTRY_COPY_CAPABILITIES = (
    ENTRY_COPY_CAPABILITY, ENTRY_COPY_VALUES_CAPABILITY, NAMED_LEGENDARY_ENTRY_COPY_CAPABILITY,
)
NAMED_LEGENDARY_ENTRY_COPY_QUERY = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',))
COPIABLE_FACE_FIELD = '_copiable_face_id'


def copiable_oracle_id(card: Any, characteristics: Mapping[str, Any] | None = None) -> str:
    """Resolve copied program provenance while retaining physical card identity."""
    values = characteristics
    if values is None:
        values = getattr(card, "annotations", None) or None
        if values is None:
            return card.oracle_id
        values = values.get("copy_overrides")
        if values is None:
            return card.oracle_id
        if (type(values) is dict or isinstance(values, Mapping)) and DEFINED_TOKEN_FACES_FIELD in values:
            values=defined_token_current_characteristics(card,values)
    if (type(values) is dict or isinstance(values, Mapping)) and COPIABLE_ORACLE_FIELD in values:
        value = values[COPIABLE_ORACLE_FIELD]
        if type(value) is not str or not value:
            raise ValueError('Copiable program provenance must be one retained identity')
        return value
    return card.oracle_id


def copied_entry_preview(card: Any, prepared: Any):
    values = prepared.event.payload.get('entry_copy')
    if values is None:
        return None
    if not isinstance(values, Mapping) or COPIABLE_ORACLE_FIELD not in values:
        raise ValueError('Prepared copy entry requires retained copiable values')
    from .shared_type_doors import SharedTypeDoors, copied_room_door_ids
    preview = replace(card, annotations={**card.annotations, 'copy_overrides':dict(values)},
        active_face=values.get(COPIABLE_FACE_FIELD))
    copied_doors = copied_room_door_ids(values)
    if copied_doors is not None:
        preview.shared_type_doors = SharedTypeDoors(copied_doors, printed=False)
    return preview


def serialize_prepared_copy_entry(prepared):
    from dataclasses import fields
    from .replacement.immutable import thaw_value
    linked_fields={'devour_sacrifices','graveyard_copy_exiles'}
    result = {field.name: getattr(prepared, field.name) for field in fields(prepared)
        if field.name not in linked_fields}
    for name in sorted(linked_fields):
        plans=getattr(prepared,name)
        if plans:result[name]=[serialize_prepared_copy_entry(v) for v in plans]
    result['transition_kind'] = prepared.transition_kind.value
    result['event'] = prepared.event.to_dict()
    for field in ('effects', 'counter_events', 'keyword_grants', 'journal'):
        result[field] = [value.to_dict() for value in getattr(prepared, field)]
    return thaw_value(result)


def restore_prepared_copy_entry(value, *, revision):
    from .semantic_runtime.zone_replacement_model import PreparedZoneChange
    from .replacement_effects import ReplaceableEvent, ReplacementEffect, ReplacementSelection
    from .entry_keyword_grants import EntryKeywordGrant
    from .zone_trigger_events import ZoneTransitionKind
    from dataclasses import fields
    linked_fields={'devour_sacrifices','graveyard_copy_exiles'}
    expected={field.name for field in fields(PreparedZoneChange) if field.name not in linked_fields}
    if not isinstance(value,Mapping) or set(value)-linked_fields!=expected:
        raise ValueError('Retained copied entry has a closed identity')
    data = dict(value)
    for name in linked_fields & data.keys():
        if type(data[name]) is not list or not data[name]:
            raise ValueError('Retained entry-cost moves require a nonempty array')
        data[name]=tuple(restore_prepared_copy_entry(v,revision=revision) for v in data[name])
    data['state_revision'] = revision  # Choices advance revision without moving this object.
    data['transition_kind'] = ZoneTransitionKind(data['transition_kind'])
    data['event'] = ReplaceableEvent.from_dict(data['event'])
    data['effects'] = tuple(ReplacementEffect.from_dict(x) for x in data['effects'])
    data['counter_events'] = tuple(ReplaceableEvent.from_dict(x) for x in data['counter_events'])
    data['keyword_grants'] = tuple(EntryKeywordGrant(**x) for x in data['keyword_grants'])
    data['journal'] = tuple(ReplacementSelection.from_dict(x) for x in data['journal'])
    return PreparedZoneChange(**data)


def _legacy_view_of_copy_query(query: ObjectQuerySpec) -> ObjectQuerySpec:
    """Validate only represented extensions, then retain the legacy checks."""
    if query.excluded_types and (query.excluded_types != ('land',) or query.types_all or query.types_any):
        raise ValueError('Qualified copy excludes only lands from the permanent domain')
    if query.numeric_characteristic is not None:
        numeric = query.numeric_characteristic
        if (query.types_all != ('creature',) or query.types_any or query.subtypes_all
                or numeric.characteristic is not TargetNumericCharacteristic.POWER
                or numeric.comparison is not TargetNumericComparison.AT_LEAST
                or query.state_predicate is not None or query.excluded_types):
            raise ValueError('Qualified copy uses one fixed creature-power minimum')
    if query.state_predicate is not None and (
            query.state_predicate != PermanentStatePredicateSpec(entered_this_turn=True)
            or query.types_all or query.types_any or query.excluded_types or query.subtypes_all):
        raise ValueError('Qualified copy history selects permanents that entered this turn')
    equipment = query.types_all == ('artifact',) and query.subtypes_all == ('equipment',)
    return replace(query, excluded_types=(), numeric_characteristic=None, state_predicate=None,
        subtypes_all=() if equipment else query.subtypes_all)


RETAINED_LEGEND_PARTNER_COPY_QUERY = ObjectQuerySpec(
    zones=('battlefield',), types_all=('creature',), controller='$controller', exclude_ref='$source.ref',
)


@dataclass(frozen=True, slots=True)
class EntryCopySpec:
    selection: ObjectQuerySpec
    exception: TokenCopyExceptionSpec = TokenCopyExceptionSpec()
    schema_version: int = 1
    predicate: EntryCopyPredicate | None = None
    conditional_exception: ConditionalCopyException | None = None
    tapped: bool = False
    controlled_shield: bool = False
    announced_x_counter: bool = False
    type_directed_counters: bool = False

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, TEMPORARY_HASTE_COPY_VERSION, NAMED_LEGENDARY_ENTRY_COPY_VERSION}:
            raise ValueError('Entry copy requires one current typed schema')
        if not isinstance(self.selection, ObjectQuerySpec) or not isinstance(self.exception, TokenCopyExceptionSpec):
            raise ValueError('Entry copy requires typed selection and copy exceptions')
        if (self.schema_version==4)!=(self.predicate is not None) or self.predicate is not None and not isinstance(self.predicate,EntryCopyPredicate):raise ValueError('Entry copy predicates require version four')
        if (self.schema_version==5)!=(self.conditional_exception is not None) or self.conditional_exception is not None and not isinstance(self.conditional_exception,ConditionalCopyException):raise ValueError('Conditional exception requires version five')
        if type(self.tapped) is not bool or self.tapped != (self.schema_version == 6):
            raise ValueError('A tapped copy choice requires version six')
        if type(self.controlled_shield) is not bool or self.controlled_shield != (self.schema_version == 7):
            raise ValueError('A controlled copy shield requires version seven')
        if type(self.announced_x_counter) is not bool or self.announced_x_counter != (self.schema_version == 8):
            raise ValueError('An announced X copy counter requires version eight')
        if (self.controlled_shield or self.announced_x_counter) and (
            self.selection != ObjectQuerySpec(zones=('battlefield',), types_all=('creature',))
            or self.exception != TokenCopyExceptionSpec()
        ):
            raise ValueError('Copy entry counters require the unqualified public creature copy')
        if type(self.type_directed_counters) is not bool or self.type_directed_counters != (self.schema_version == 9):
            raise ValueError('Type-directed copy counters require version nine')
        if self.type_directed_counters and (
            self.selection != ObjectQuerySpec(zones=('battlefield',), types_any=('creature', 'planeswalker'), controller='$controller')
            or self.exception != TokenCopyExceptionSpec(remove_legendary=True)
        ):
            raise ValueError('Type-directed counters require the controlled creature or planeswalker copy')
        if self.legendary_snow != (self.exception.schema_version == 4):
            raise ValueError('Legendary snow entry copies require version ten')
        if self.legendary_snow and (
            self.selection != ObjectQuerySpec(zones=('battlefield',), controller='$controller')
            or self.exception != LEGENDARY_SNOW_EXCEPTION
        ):
            raise ValueError('Legendary snow entry requires a controlled permanent copy')
        if self.conditional_vanishing != (self.exception.schema_version == 5):
            raise ValueError('Conditional Vanishing copies require version eleven')
        if self.conditional_vanishing and self.selection != ObjectQuerySpec(zones=('battlefield',), types_all=('creature',)):
            raise ValueError('Conditional Vanishing requires the unqualified public creature copy')
        query = _legacy_view_of_copy_query(self.selection) if self.schema_version == 2 else self.selection
        if self.exception.schema_version == RETAINED_LEGEND_PARTNER_VERSION:
            if self.schema_version != 1 or query != RETAINED_LEGEND_PARTNER_COPY_QUERY:
                raise ValueError('The retained legend and Partner abilities require another creature you control')
            query = replace(query, exclude_ref=None)
        if self.exception.schema_version == NAMED_LEGENDARY_COPY_VERSION:
            raise ValueError("Named legendary occurrence exceptions require their resolving copy owner")
        named_legendary = self.schema_version == NAMED_LEGENDARY_ENTRY_COPY_VERSION
        if (named_legendary != (self.exception.schema_version == NAMED_LEGENDARY_RETURN_COPY_VERSION)
                or named_legendary and query != NAMED_LEGENDARY_ENTRY_COPY_QUERY):
            raise ValueError('Named legendary copy requires its exact public creature selection and exception')
        if self.temporary_haste and (
            query != TEMPORARY_HASTE_COPY_QUERY or self.exception != TEMPORARY_HASTE_COPY_EXCEPTION
        ):
            raise ValueError('Temporary haste entry copies require the exact public creature and haste exception')
        if self.face_up_or_entry or self.retains_color:
            from .ability_fragments import GrantedTriggeredAbilitySpec, canonical_ability_fragments

            expected = (FACE_UP_OR_ENTRY_COPY_QUERY if self.face_up_or_entry
                        else ObjectQuerySpec(zones=('battlefield',), types_all=('creature',)))
            granted = canonical_ability_fragments(self.exception.add_ability_fragments)
            if (query != expected
                    or replace(self.exception, add_ability_fragments=()) != TokenCopyExceptionSpec()
                    or len(granted) != 1 or not isinstance(granted[0], GrantedTriggeredAbilitySpec)
                    or granted[0].schema_version != 1 or granted[0].event != 'step.begin'):
                raise ValueError('This entry copy requires its public creature query and one typed step grant')
            query = replace(query, exclude_ref=None)
        if self.graveyard_pair and (query != GRAVEYARD_PAIR_COPY_QUERY or self.exception != TokenCopyExceptionSpec()):
            raise ValueError('Graveyard entry copy requires two selected public creature cards')
        if self.schema_version in {3,4,13} and query.zones==('graveyard',):
            if query!=ObjectQuerySpec(zones=('graveyard',),types_all=('creature',)):raise ValueError('Graveyard copy selects only public creature cards')
            query=replace(query,zones=('battlefield',))
        if self.tapped and query.zones == ('graveyard',):
            if query != ObjectQuerySpec(zones=('graveyard',), types_all=('land',)):
                raise ValueError('Tapped graveyard copies select public land cards')
            query = replace(query, zones=('battlefield',))
        if 'cave' in self.exception.add_subtypes and not (
            self.tapped and self.selection == ObjectQuerySpec(zones=('graveyard',), types_all=('land',))
        ):
            raise ValueError('The Cave addition requires a tapped graveyard land copy')
        permanent_types = {'artifact', 'battle', 'creature', 'enchantment', 'land', 'planeswalker'}
        if (query.zones != ('battlefield',) or query.owner is not None
                or query.controller not in {None, '$controller'}
                or query.excluded_controllers not in {(), ('$controller',)}
                or query.controller is not None and query.excluded_controllers
                or not set((*query.types_all, *query.types_any)) <= permanent_types
                or query.types_all and query.types_any
                or query.include_phased_out or query.known_to_actor is not None
                or query.exclude_ref is not None or query.state_predicate is not None
                or query.numeric_characteristic is not None
                or any((query.excluded_types, query.subtypes_any, query.excluded_subtypes,
                    query.supertypes_all, query.colors_all, query.colors_any, query.colors_none, query.keywords_all,
                    query.keywords_none, query.token is not None, query.tapped is not None,
                    query.commander is not None, query.colorless is not None,
                    query.minimum_color_count is not None))
                or any(canonical_creature_subtype(v) != v for v in query.subtypes_all)
                or query.subtypes_all and query.types_all != ('creature',)):
            raise ValueError('Entry copy selection is outside the closed public permanent domain')

    @property
    def graveyard_copy_keyword_dependencies(self) -> tuple[str, ...]:
        if self.schema_version != 3 or self.selection.zones != ("graveyard",) or "Menace" not in self.exception.add_keywords:
            return ()
        from .keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES

        return FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Menace"]

    @property
    def legendary_snow(self) -> bool:
        return self.schema_version == 10

    @property
    def conditional_vanishing(self) -> bool:
        return self.schema_version == 11

    @property
    def face_up_or_entry(self) -> bool:
        return self.schema_version == 12

    @property
    def graveyard_pair(self) -> bool:
        return self.schema_version == 13

    @property
    def retains_color(self) -> bool:
        return self.schema_version == 14

    @property
    def temporary_haste(self) -> bool:
        return self.schema_version == TEMPORARY_HASTE_COPY_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            'schema_version': self.schema_version, 'selection': self.selection.to_dict(),
            'exception': self.exception.to_dict(),
            **({'predicate': self.predicate.to_dict()} if self.predicate is not None else {}),
            **({'conditional_exception': self.conditional_exception.to_dict()} if self.conditional_exception is not None else {}),
            **({'tapped': True} if self.tapped else {}),
            **({'controlled_shield': True} if self.controlled_shield else {}),
            **({'announced_x_counter': True} if self.announced_x_counter else {}),
            **({'type_directed_counters': True} if self.type_directed_counters else {}),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> 'EntryCopySpec':
        if not isinstance(value, Mapping):
            raise ValueError('Entry copy fields are closed')
        extra = {4: {'predicate'}, 5: {'conditional_exception'}, 6: {'tapped'},
                 7: {'controlled_shield'}, 8: {'announced_x_counter'}, 9: {'type_directed_counters'}}
        version = value.get('schema_version')
        if type(version) is not int or set(value) != {'schema_version', 'selection', 'exception'} | extra.get(version, set()):
            raise ValueError('Entry copy fields are closed')
        try:
            return cls(ObjectQuerySpec.from_dict(value['selection']),
                TokenCopyExceptionSpec.from_dict(value['exception']), value['schema_version'],
                EntryCopyPredicate.from_dict(value['predicate']) if value['schema_version']==4 else None,
                ConditionalCopyException.from_dict(value['conditional_exception']) if value['schema_version']==5 else None,
                tapped=value.get('tapped', False), controlled_shield=value.get('controlled_shield', False),
                announced_x_counter=value.get('announced_x_counter', False),
                type_directed_counters=value.get('type_directed_counters', False))
        except (TypeError, KeyError) as exc:
            raise ValueError('Entry copy fields are malformed') from exc
