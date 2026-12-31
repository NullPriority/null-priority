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
DISTINCT_LAND_COPY_CAPABILITY = "replacement.entry.copy_creature_nonlegendary_distinct_lands_pt"
DISTINCT_LAND_COPY_DEPENDENCIES = (
    DISTINCT_LAND_COPY_CAPABILITY, "continuous.characteristics.composition_copiable_values",
    "continuous.characteristics.query_power_toughness_definition",
    "quantity_expression.distinct_public_names", "zone.change.destination_replacement",
)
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
OWN_GRAVEYARD_NAMED_COPY_VERSION = 17
OWN_GRAVEYARD_NAMED_COPY_HANDLER = "replacement.zone.entry-copy.v17"
OWN_GRAVEYARD_NAMED_COPY_QUERY = ObjectQuerySpec(
    zones=("graveyard",), types_all=("creature",), owner="$controller",
)
OWN_GRAVEYARD_NAMED_COPY_CAPABILITIES = (
    ENTRY_COPY_CAPABILITY, ENTRY_COPY_VALUES_CAPABILITY, "zone.entry.copy_source_predicates",
    "replacement.entry.graveyard_this_turn_copy_legendary_trill",
)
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


def validate_copy_scope(values, raw_scope):
    """Check every captured layer before it can grant acquired replacements."""
    from .replacement.immutable import immutable_fingerprint
    from .copy_value_types import validate_copy_fields

    validate_copy_fields(values)
    if raw_scope is not None:
        from .replacement.face_status_copy import ScopedCopyValues

        history = ScopedCopyValues.from_dict(raw_scope)
        if not history.ordered or immutable_fingerprint(history.effective.values) != immutable_fingerprint(
                values):
            raise ValueError("Scoped copy does not grant the selected form")
        # Expiration can expose a superseded layer, including its inactive face.
        for layer in (history.baseline, *(state for _, state in history.ordered)):
            if layer.values is not None:
                validate_copy_fields(layer.values)


LINKED_TRIGGER_EVENT_KIND = "trigger.linked"


def _validated_copy_choices(event, effects, journal):
    """Validate accepted top-level copy choices along the CR 707.9 chain."""
    if not journal:
        return ()
    from .replacement.operations import SetField, GraveyardCopyEntryOperation

    candidates = {effect.effect_id: effect for effect in effects
                  if any(isinstance(op, GraveyardCopyEntryOperation) or (isinstance(op, SetField) and op.field == "entry_copy")
                         for op in effect.operations)}
    # A decline leaves the previous form intact. Counter replacements have
    # child paths and cannot designate the winning copy.
    accepted = [candidates[row.effect_id] for row in journal
                if row.event_id == event.event_id and not row.path and row.effect_id in candidates]
    if not accepted:
        return ()
    from .replacement.face_status_copy import ENTRY_COPY_HISTORY_FIELD
    from .replacement.immutable import immutable_fingerprint

    # A later choice is available only through the preceding selected form.
    # A graveyard operation computes its form dynamically, so resume checking
    # at the next explicit SetField. Declines never advance the form.
    prior = None
    seen = set()
    occurrences = set()
    for choice in accepted:
        occurrence = choice.occurrence_id
        if occurrence is not None and occurrence in occurrences:
            raise ValueError("Copy ability occurrence was already consumed")
        occurrences.add(occurrence)
        fields = {}
        for op in choice.operations:
            if isinstance(op, SetField) and op.field in ("entry_copy", "entry_copy_form", "entry_copy_source", ENTRY_COPY_HISTORY_FIELD):
                if op.field in fields:
                    raise ValueError("Ambiguous copy operation")
                fields[op.field] = op.value
        if "entry_copy" in fields:
            validate_copy_scope(fields["entry_copy"], fields.get(ENTRY_COPY_HISTORY_FIELD))
        if choice.effect_id in seen:
            raise ValueError("Duplicate accepted copy choice")
        seen.add(choice.effect_id)
        guards = getattr(choice, "conditions", {})
        if "object_ref" in guards and guards["object_ref"].get("eq") != event.payload.get("object_ref"):
            raise ValueError("Copy choice belongs to another incarnation")
        if prior is not None and "entry_copy_form" in guards and guards["entry_copy_form"].get("eq") != prior:
            raise ValueError("Copy choice does not follow the selected form")
        prior = fields.get("entry_copy_form")

    final = accepted[-1]
    if event.payload.get(ENTRY_COPY_HISTORY_FIELD) is not None and not any(
            isinstance(op, SetField) and op.field == ENTRY_COPY_HISTORY_FIELD for op in final.operations):
        raise ValueError("Final copy choice did not grant a scoped history")
    for op in final.operations:
        if isinstance(op, SetField) and op.field in ("entry_copy", "entry_copy_form", "entry_copy_source", ENTRY_COPY_HISTORY_FIELD):
            if immutable_fingerprint(event.payload.get(op.field)) != immutable_fingerprint(op.value):
                raise ValueError("Retained entry disagrees with its final copy choice")
    return tuple(accepted)


def superseded_copy_occurrences(event, effects, journal) -> frozenset[str]:
    """CR 707.9g. Return copy occurrences overridden by a later copy effect."""
    accepted = _validated_copy_choices(event, effects, journal)
    if len(accepted) < 2:
        return frozenset()
    final_occurrence = accepted[-1].occurrence_id
    return frozenset(
        effect.occurrence_id
        for effect in accepted[:-1]
        if effect.occurrence_id is not None and effect.occurrence_id != final_occurrence
    )


def copy_linked_trigger_is_active(event, effects, journal, occurrence_id: str) -> bool:
    """CR 707.9g. Only the final applied copy effect keeps its linked trigger."""
    if type(occurrence_id) is not str or not occurrence_id:
        raise ValueError("Linked copy trigger requires a nonempty occurrence ID")
    accepted = _validated_copy_choices(event, effects, journal)
    if not accepted:
        return False
    return accepted[-1].occurrence_id == occurrence_id


def finalized_copy_event(event, effects, journal):
    """CR 707.9e/g. Drop superseded counter trees and linked triggers."""
    accepted = _validated_copy_choices(event, effects, journal)
    if not accepted:
        return event
    from .replacement.operations import CreateAffectedObjectCounter

    final = accepted[-1]
    superseded_counters = {
        op.source_ref for effect in accepted[:-1] for op in effect.operations
        if isinstance(op, CreateAffectedObjectCounter)
        and op.source_ref == effect.occurrence_id and op.source_ref != final.occurrence_id
    }
    superseded_triggers = {
        effect.occurrence_id for effect in accepted[:-1]
        if effect.occurrence_id is not None and effect.occurrence_id != final.occurrence_id
    }
    if not superseded_counters and not superseded_triggers:
        return event
    children = tuple(
        child for child in event.children
        if not (
            (child.kind == "counter.place" and child.payload.get("source") in superseded_counters)
            or (child.kind == LINKED_TRIGGER_EVENT_KIND and child.payload.get("source") in superseded_triggers)
        )
    )
    return replace(event, children=children) if len(children) != len(event.children) else event


def copied_entry_preview(card: Any, prepared: Any):
    values = prepared.event.payload.get('entry_copy')
    if values is None:
        return None
    from copy import deepcopy
    from .replacement.face_status_copy import ENTRY_COPY_HISTORY_FIELD
    if "object_ref" in prepared.event.payload and prepared.event.payload["object_ref"] != card.ref:
        raise ValueError("Copied entry preview references another incarnation")
    _check_copy_incarnation(prepared.event, getattr(card, "logical_object_id", None))
    validate_copy_scope(values, prepared.event.payload.get(ENTRY_COPY_HISTORY_FIELD))
    if hasattr(prepared, "object_id") or hasattr(prepared, "logical_object_id"):
        if (getattr(prepared, "object_id", None) != card.object_id
                or getattr(prepared, "logical_object_id", None) != card.logical_object_id):
            raise ValueError("Copied entry requires its original entrant incarnation")
    # A prospective attachment or protector choice must not mutate the live
    # entrant or read the previous incarnation's as-enters selections.
    tapped = prepared.event.payload.get("tapped", False)
    return deepcopy(entry_copy_view(card, values, tapped=tapped))


def _check_copy_incarnation(event, logical_id):
    if event.payload.get("logical_object_id", logical_id) != logical_id:
        raise ValueError("Copied entry event references another incarnation")


def entry_copy_view(card, values, *, tapped=False):
    """Use the same fresh physical status for acquired producers and final choices."""
    from .copy_value_types import fresh_copy_annotations

    annotations = fresh_copy_annotations(card, values)
    if type(tapped) is not bool:
        raise ValueError("Expected boolean copied entry tap status")
    from dataclasses import fields

    # Some prospective views carry only identity and characteristic fields.
    from .shared_type_doors import SharedTypeDoors, copied_room_door_ids

    doors = copied_room_door_ids(values)
    status = dict(shared_type_doors=SharedTypeDoors(doors, printed=False) if doors else None,
                  temporary_keywords=[], goaded_by=[], regeneration_shields=0, suspected_at=None,
                  monstrous_value=None, renowned=False, harnessed=False, class_level=None,
                  attached_to=None, transform_count=0, source_continuity=None,
                  tapped=tapped, face_down=False, phased_out=False, phasing_record=None,
                  counters={}, keyword_counter_timestamps={}, marked_damage=0, deathtouch_damage=False)
    if doors:
        status["zone"] = "battlefield"
    return replace(card, annotations=annotations, active_face=values.get(COPIABLE_FACE_FIELD),
                   **{f.name: status[f.name] for f in fields(card) if f.name in status})


def serialize_prepared_copy_entry(prepared):
    from dataclasses import fields
    from .replacement.immutable import thaw_value
    linked_fields={'devour_sacrifices','graveyard_copy_exiles'}
    result = {field.name: getattr(prepared, field.name) for field in fields(prepared)
        if field.name not in linked_fields}
    for name in sorted(linked_fields):
        plans=getattr(prepared,name)
        if plans:result[name]=[serialize_prepared_copy_entry(v) for v in plans]
    if prepared.entry_land_discard is not None:
        result['entry_land_discard'] = serialize_prepared_copy_entry(prepared.entry_land_discard)
    if prepared.entry_basic_land_sacrifice is not None:
        result['entry_basic_land_sacrifice'] = serialize_prepared_copy_entry(prepared.entry_basic_land_sacrifice)
    if prepared.entry_admission is not None:
        from dataclasses import asdict
        result['entry_admission'] = asdict(prepared.entry_admission)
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
    if data['entry_land_discard'] is not None:
        data['entry_land_discard'] = restore_prepared_copy_entry(data['entry_land_discard'], revision=revision)
    if data['entry_basic_land_sacrifice'] is not None:
        data['entry_basic_land_sacrifice'] = restore_prepared_copy_entry(data['entry_basic_land_sacrifice'], revision=revision)
    if data['entry_admission'] is not None:
        from .semantic_runtime.entry_admission import BattlefieldEntryAdmission
        from .continuous_effect_model import ContinuousObjectIdentity
        admission = data['entry_admission']
        if (not isinstance(admission, Mapping)
                or set(admission) != {f.name for f in fields(BattlefieldEntryAdmission)}
                or not isinstance(admission['subject'], Mapping)
                or set(admission['subject']) != {f.name for f in fields(ContinuousObjectIdentity)}):
            raise ValueError('Malformed copied entry admission')
        data['entry_admission'] = BattlefieldEntryAdmission(**{
            **admission, 'subject': ContinuousObjectIdentity(**admission['subject']),
        })
    data['state_revision'] = revision  # Choices advance revision without moving this object.
    data['transition_kind'] = ZoneTransitionKind(data['transition_kind'])
    data['event'] = ReplaceableEvent.from_dict(data['event'])
    if data['event'].payload.get('entry_copy') is not None:
        from .copy_value_types import CopySnapshot
        event = data['event']
        from .replacement.face_status_copy import ENTRY_COPY_HISTORY_FIELD
        _check_copy_incarnation(event, data['logical_object_id'])
        CopySnapshot(event.payload['entry_copy'])
        validate_copy_scope(event.payload['entry_copy'], event.payload.get(ENTRY_COPY_HISTORY_FIELD))
        if data['entry_tapped'] is not event.payload.get('tapped', False):
            raise ValueError("Retained copied entry disagrees with its tap status")
    from .rules.entry_land_discard import paid_selection
    if paid_selection(data['event']) is not None and data['entry_land_discard'] is None:
        raise ValueError('Retained copied entry lost its selected discard')
    from .rules.entry_basic_land_sacrifice import paid_sacrifice_selection
    if paid_sacrifice_selection(data['event']) is not None and data['entry_basic_land_sacrifice'] is None:
        raise ValueError('Retained copied entry lost its selected sacrifice')
    data['effects'] = tuple(ReplacementEffect.from_dict(x) for x in data['effects'])
    data['counter_events'] = tuple(ReplaceableEvent.from_dict(x) for x in data['counter_events'])
    data['keyword_grants'] = tuple(EntryKeywordGrant(**x) for x in data['keyword_grants'])
    data['journal'] = tuple(ReplacementSelection.from_dict(x) for x in data['journal'])
    if finalized_copy_event(data["event"], data["effects"], data["journal"]) is not data["event"]:
        raise ValueError("Retained copied entry has superseded counters")
    if data["event"].payload.get("entry_copy") is not None:
        from .semantic_runtime.zone_preparation_results import zone_counter_events

        if data["counter_events"] != zone_counter_events(data["event"]):
            raise ValueError("Retained counter list differs from the final copied entry")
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
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, TEMPORARY_HASTE_COPY_VERSION, NAMED_LEGENDARY_ENTRY_COPY_VERSION, OWN_GRAVEYARD_NAMED_COPY_VERSION}:
            raise ValueError('Entry copy requires one current typed schema')
        if not isinstance(self.selection, ObjectQuerySpec) or not isinstance(self.exception, TokenCopyExceptionSpec):
            raise ValueError('Entry copy requires typed selection and copy exceptions')
        if self.distinct_land_definition:
            self._validate_distinct_land_definition()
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
        if self.schema_version == OWN_GRAVEYARD_NAMED_COPY_VERSION:
            if (query != OWN_GRAVEYARD_NAMED_COPY_QUERY or not self.exception.name
                    or self.exception != TokenCopyExceptionSpec(
                        schema_version=3, name=self.exception.name, add_subtypes=("trill",),
                    )):
                raise ValueError("Named graveyard copy requires the original name and added subtype")
            query = replace(query, zones=("battlefield",), owner=None)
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
    def distinct_land_definition(self) -> bool:
        return any(fragment.get("kind") == "query_power_toughness_definition"
                   for fragment in self.exception.add_ability_fragments)

    def _validate_distinct_land_definition(self):
        from .ability_fragments import canonical_ability_fragments
        from .characteristic_fragments import (
            DISTINCT_LAND_NAMES_QUERY, CharacteristicQuantityReduction, CharacteristicQuantityScope,
            CharacteristicQuantitySpec, QueryPowerToughnessDefinitionSpec,
        )

        quantity = CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE, query=DISTINCT_LAND_NAMES_QUERY,
            schema_version=2, reduction=CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES,
        )
        definition = QueryPowerToughnessDefinitionSpec(quantity, define_power=True, define_toughness=True)
        if (self.schema_version != 1
                or self.selection != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
                or replace(self.exception, add_ability_fragments=()) != TokenCopyExceptionSpec(remove_legendary=True)
                or canonical_ability_fragments(self.exception.add_ability_fragments) != (definition,)):
            raise ValueError("The copy requires any battlefield creature, nonlegendary and both distinct-land stats")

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
