from __future__ import annotations

"""Qualified destination redirection through the canonical replacement boundary."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..token_creation import PreparedTokenObject, PreparedCounterPlacements
    from ..replacement.model import ReplacementSelection
    from .zone_replacement_model import PreparedZoneChange
from ..graveyard_exile_model import (
    DIRECT_TOKEN_HANDLER, DIRECT_TOKEN_DEPENDENCIES, DIRECT_TOKEN_FIELD, DirectTokenResult,
    validate_direct_token_descriptor, GraveyardExileScope,GraveyardExileSpec,GRAVEYARD_EXILE_HANDLER,GRAVEYARD_EXILE_DEPENDENCIES,
)
from ..replacement.model import ReplaceableEvent,AffectedObject,ReplacementEffect,ReplacementClass
from ..replacement.applicability import condition_matches
from .context import SemanticNodeError
from .zone_replacement_model import ZoneDestinationIntent


@dataclass(frozen=True, slots=True)
class GraveyardExileReplacementHandler:
    handler_id: str = GRAVEYARD_EXILE_HANDLER
    schema_version: int = 1
    family: str = 'replacement.zone.destination'
    event: str = 'zone.change'
    rule_references: tuple[str,...] = ('108.2','110.1','111.8','614.1a','614.4','614.5','614.6','616.1','700.4','730.3e')
    capability_dependencies: tuple[str,...] = GRAVEYARD_EXILE_DEPENDENCIES

    def validate(self,descriptor):
        try:return GraveyardExileSpec.from_descriptor(descriptor)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc

    def source_replacement_effect(self,descriptor,*,source_ref,source_controller,component_id,source_context=None):
        spec=self.validate(descriptor)
        if any(type(value) is not str or not value for value in (source_ref,source_controller,component_id)):
            raise SemanticNodeError('Qualified exile requires its exact current source identity')
        if spec.scope is GraveyardExileScope.SOURCE_DIES:
            conditions = spec.conditions(source_controller, source_ref=source_ref,
                                         logical_id=getattr(source_context, "logical_object_id", None))
        else:
            conditions = spec.conditions(source_controller)
        return ReplacementEffect(effect_id=f'{self.handler_id}:{source_ref}:{component_id}',
            source_id=source_ref,event_kind=self.event,replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            operations=({'op':'set','field':'destination','value':'exile'},),
            label=f'{source_ref}: exile the qualifying object instead')

    def replacement_effect(self,descriptor,context):
        return self.source_replacement_effect(descriptor,source_ref=context.source_ref,
            source_controller=context.source_controller,component_id=context.component_id or self.validate(descriptor).scope.value)

    def lower(self,descriptor,context):
        effect=self.replacement_effect(descriptor,context)
        event=ReplaceableEvent(event_id='qualified-exile-probe',kind=self.event,affected_player=None,
            affected_object=AffectedObject(object_id=context.object_id,owner=context.object_owner,controller=context.object_controller),
            payload={'origin':context.origin,'destination':context.destination,
                'object_kind':'card' if context.is_card_object else 'noncard','object_types':list(context.object_types),
                'owner':context.object_owner})
        if not condition_matches(effect.conditions,event):return ()
        return (ZoneDestinationIntent(self.handler_id,context.source_ref,'exile',()),)


from ..rules.zone_replacement_token_trigger import (
    DEPENDENCIES as TOKEN_TRIGGER_DEPENDENCIES, HANDLER as TOKEN_TRIGGER_HANDLER,
    PAYLOAD_FIELD, ReplacementTokenSource, parse_descriptor,
)
from ..replacement.operations import SetField


@dataclass(frozen=True, slots=True)
class GraveyardExileTokenTriggerHandler(GraveyardExileReplacementHandler):
    handler_id: str = TOKEN_TRIGGER_HANDLER
    capability_dependencies: tuple[str, ...] = TOKEN_TRIGGER_DEPENDENCIES
    rule_references: tuple[str, ...] = ("603.3", "603.12", "614.4", "614.5", "614.6", "616.1", "700.4")

    def validate(self, descriptor):
        try:
            return parse_descriptor(descriptor)[0]
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def source_replacement_effect(self, descriptor, *, source_ref, source_controller, component_id, source_context=None):
        if (not isinstance(source_context, ReplacementTokenSource)
                or (source_context.ref, source_context.controller) != (source_ref, source_controller)):
            raise SemanticNodeError("A replacement token trigger needs its original source snapshot")
        base = GraveyardExileReplacementHandler.source_replacement_effect(
            self, descriptor, source_ref=source_ref, source_controller=source_controller, component_id=component_id,
        )
        _, program = parse_descriptor(descriptor)
        return replace(base, operations=(*base.operations,
            SetField(PAYLOAD_FIELD, {"source": source_context.to_dict(), "program": program.to_dict()}),
        ))


@dataclass(frozen=True, slots=True)
class GraveyardExileCreateTokenHandler(GraveyardExileReplacementHandler):
    handler_id: str = DIRECT_TOKEN_HANDLER
    capability_dependencies: tuple[str, ...] = DIRECT_TOKEN_DEPENDENCIES
    rule_references: tuple[str, ...] = ("111.2", "614.1a", "614.4", "614.5", "614.6", "616.1", "700.4", "731.3e")

    def validate(self, descriptor):
        try:
            return validate_direct_token_descriptor(descriptor)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def source_replacement_effect(self, descriptor, *, source_ref, source_controller, component_id, source_context=None):
        from ..continuous_effect_model import ContinuousObjectIdentity

        if not isinstance(source_context, ContinuousObjectIdentity):
            raise SemanticNodeError("Immediate token creation needs a physical and logical source snapshot")
        base = GraveyardExileReplacementHandler.source_replacement_effect(
            self, descriptor, source_ref=source_ref, source_controller=source_controller, component_id=component_id,
        )
        result = DirectTokenResult(source_ref, source_context.object_id, source_context.logical_object_id,
                                   source_controller, component_id)
        return replace(base, operations=(*base.operations, SetField(DIRECT_TOKEN_FIELD, result.to_dict())),
                       label=f"{source_ref}: exile the creature and create a Zombie token instead")


@dataclass(frozen=True, slots=True)
class DirectTokenPlan:
    source: DirectTokenResult
    event_id: str
    selection_id: str
    objects: tuple[PreparedTokenObject, ...]
    counters: PreparedCounterPlacements
    entries: tuple[PreparedZoneChange, ...]
    journal: tuple[ReplacementSelection, ...]


_TOKEN_PREFIX = "token.create.zone:"
_TOKEN_REASON = "selected graveyard exile replacement"


def direct_token_event_ref(event_id):
    if type(event_id) is not str or not event_id.startswith(_TOKEN_PREFIX):
        return None
    digest, separator, ref = event_id.removeprefix(_TOKEN_PREFIX).partition(":")
    if not separator or not ref or len(digest) != 24 or any(char not in "0123456789abcdef" for char in digest):
        return None
    return ref


def direct_token_event_id(batch):
    from ..replacement.model import ReplacementEventBatch

    if not isinstance(batch, ReplacementEventBatch) or type(batch.batch_id) is not str or not batch.events:
        return None
    identity = batch.batch_id.removeprefix("replacement:")
    if direct_token_event_ref(identity) is not None and batch.batch_id == "replacement:" + identity:
        return identity
    return None


def direct_token_is_pending(batch):
    return (direct_token_event_id(batch) is not None
            and all(event.kind in {"token.create", "zone.change", "counter.place"} for event in batch.events))


def scope_direct_token_selection(batch, selection):
    if not direct_token_is_pending(batch):
        return selection
    if isinstance(selection, Mapping):
        selection = dict(selection)
        if "event_id" in selection:
            selection["token_event_id"] = selection.pop("event_id")
    else:
        selection = {"effect_id": selection}
    return {**selection, "event_id": direct_token_event_id(batch)}


def direct_token_cost_selections(journal, ref):
    from ..replacement.model import ReplacementEffectError

    result = []
    for identity, values in journal.items():
        if direct_token_event_ref(identity) != ref:
            continue
        if not isinstance(values, (list, tuple)) or not values:
            raise ReplacementEffectError("Malformed token replacement cost journal")
        for value in values:
            if type(value) is str and value:
                value = {"event_id": identity, "effect_id": value}
            if not isinstance(value, Mapping) or value.get("event_id") != identity:
                raise ReplacementEffectError("Mismatched token replacement cost identity")
            result.append(value)
    return tuple(result)


def split_direct_token_selections(selections):
    from ..replacement.model import ReplacementSelection

    remaining, token = [], []
    for selection in selections:
        identity = (selection.get("event_id") if isinstance(selection, Mapping)
                    else selection.event_id if isinstance(selection, ReplacementSelection) else None)
        if direct_token_event_ref(identity) is None:
            remaining.append(selection)
        else:
            token.append((identity, selection))
    return tuple(remaining), tuple(token)


def _token_selection(value, error_type):
    from ..replacement.model import ReplacementSelection

    if isinstance(value, ReplacementSelection):
        return value.effect_id
    selected = dict(value)
    selected.pop("event_id")
    if "token_event_id" in selected:
        selected["event_id"] = selected.pop("token_event_id")
    if type(selected.get("effect_id")) is not str or not selected["effect_id"]:
        raise error_type("A token replacement needs a selected effect")
    return selected["effect_id"] if set(selected) == {"effect_id"} else selected


def _selected_token(plan, error_type):
    if plan.event is None or DIRECT_TOKEN_FIELD not in plan.event.payload:
        return None
    marker = plan.event.payload[DIRECT_TOKEN_FIELD]
    try:
        source = DirectTokenResult.from_dict(marker)
    except (ValueError, TypeError) as exc:
        raise error_type("Invalid immediate token replacement") from exc
    effect = next((item for item in plan.effects if item.effect_id == source.effect_id), None)
    if (effect is None or effect.source_id != source.ref or source.effect_id not in plan.event.applied_effects
            or effect.operations != (SetField("destination", "exile"), SetField(DIRECT_TOKEN_FIELD, marker))):
        raise error_type("Immediate token result lacks its selected replacement")
    if plan.destination != "exile" or plan.event.payload.get("destination") != "exile":
        return None
    fingerprint = sha256(repr((plan.logical_object_id, source.logical_object_id, source.effect_id)).encode()).hexdigest()
    return source, f"{_TOKEN_PREFIX}{fingerprint[:24]}:{plan.event.payload['object_ref']}"


def _prepare_token_result(host, plan, source, identity, selections, offset):
    from .. import token_creation as tokens
    from ..graveyard_exile_model import direct_token_descriptor
    from ..replacement import ReplacementChoiceRequired

    creation = direct_token_descriptor()["creation"]
    try:
        preview = tokens.preview_token_creation(
            host, source.controller, name=creation["name"], quantity=creation["quantity"],
            characteristics=creation["characteristics"], attacking_groups=(),
            origin=tokens.TokenCreationOrigin.REPLACEMENT, replacement_selections=selections,
        )
        specs = tokens._preflight_aura_token_specs(host, source.controller, preview.specs, seal_identity=True)
        objects = tokens._prepare_token_objects(
            host, source.controller, specs, creation_timestamp=host.state.timestamp_sequence + 1,
            reference_offset=offset,
        )
        if not objects and preview.remaining_selections:
            raise tokens.TokenCreationError("No token entry can consume the supplied choices")
        objects, counters, entries = tokens._prepare_token_entry_counters(
            host, source.controller, objects, preview.remaining_selections,
        )
    except ReplacementChoiceRequired as pending:
        batch_id = "replacement:" + identity
        raise ReplacementChoiceRequired(
            batch=replace(pending.batch, batch_id=batch_id), effects=pending.effects,
            pending=replace(pending.pending, batch_id=batch_id),
        ) from pending
    return DirectTokenPlan(source, plan.event.event_id, identity, objects, counters,
                           tuple(entries.values()), preview.journal)


def _bind_token_plans(plan, batches):
    def bind(child):
        return _bind_token_plans(child, batches) if child is not None else None

    return replace(plan, direct_token_plan=batches.get(plan.object_id),
                   devour_sacrifices=tuple(map(bind, plan.devour_sacrifices)),
                   graveyard_copy_exiles=tuple(map(bind, plan.graveyard_copy_exiles)),
                   entry_land_discard=bind(plan.entry_land_discard),
                   entry_basic_land_sacrifice=bind(plan.entry_basic_land_sacrifice))


def prepare_direct_token_results(host, prepared, selections=(), *, error_type):
    from .zone_life_followup import _all_zone_plans

    requests = [(plan, *result) for plan in _all_zone_plans(prepared.values())
                if (result := _selected_token(plan, error_type)) is not None]
    if not requests and not selections:
        return prepared
    if host is None:
        raise error_type("Immediate token results require a pre-move battlefield")
    from ..token_creation import TokenCreationError, CounterPlacementError

    seats = tuple(host.apnap_order())
    requests = [item for item in requests if item[1].controller in seats]
    if {key for key, _ in selections} - {identity for _, _, identity in requests}:
        raise error_type("Token replacement choice has no selected exile")
    batches = {}
    offset = 0
    for plan, source, identity in sorted(requests, key=lambda item: seats.index(item[1].controller)):
        scoped = tuple(_token_selection(value, error_type) for key, value in selections if key == identity)
        try:
            batch = _prepare_token_result(host, plan, source, identity, scoped, offset)
        except (TokenCreationError, CounterPlacementError) as exc:
            raise error_type(str(exc)) from exc
        batches[plan.object_id] = batch
        offset += len(batch.objects)
    return {key: _bind_token_plans(plan, batches) for key, plan in prepared.items()}


def _plans(prepared):
    return prepared.values() if isinstance(prepared, Mapping) else prepared


def validate_direct_token_results(host, prepared):
    from ..errors import GameRuleError

    for plan in _plans(prepared):
        selected = _selected_token(plan, GameRuleError)
        batch = getattr(plan, "direct_token_plan", None)
        if selected is None or selected[0].controller not in host.active_seats:
            if batch is not None:
                raise GameRuleError("Unexpected token replacement plan")
            continue
        source, identity = selected
        card = host.state.cards.get(source.object_id)
        if (not isinstance(batch, DirectTokenPlan) or (batch.source, batch.selection_id) != (source, identity)
                or batch.event_id != plan.event.event_id or card is None or card.ref != source.ref
                or card.logical_object_id != source.logical_object_id or card.controller != source.controller
                or card.zone != "battlefield" or card.phased_out
                or tuple(obj.object_id for obj in batch.objects) != tuple(entry.object_id for entry in batch.entries)):
            raise GameRuleError("Selected exile no longer matches its preflight token source")


def commit_direct_token_results(host, prepared):
    from .. import token_creation as tokens
    from ..errors import GameRuleError
    from ..graveyard_exile_model import direct_token_descriptor

    batches = [plan.direct_token_plan for plan in _plans(prepared) if getattr(plan, "direct_token_plan", None) is not None]
    records = []
    for batch in sorted(batches, key=lambda item: int(item.objects[0].ref[1:]) if item.objects else 0):
        if not batch.objects:
            continue
        timestamp = host.state.timestamp_sequence + 1
        objects = tuple(replace(obj, zone_timestamp=timestamp) for obj in batch.objects)
        try:
            created, components, counters = tokens._commit_prepared_token_entries(
                host, batch.source.controller, objects, creation_timestamp=timestamp,
                prepared_counters=batch.counters, prepared_entries={entry.object_id: entry for entry in batch.entries},
                reason=_TOKEN_REASON,
            )
        except tokens.TokenCreationError as exc:
            raise GameRuleError(str(exc)) from exc
        creation = direct_token_descriptor()["creation"]
        record = tokens.CommittedTokenCreation(batch.source.controller, tuple(created), creation["name"],
                                               creation["quantity"], tuple(components), batch.journal)
        records.append((record, batch.counters, counters))
    return tuple(records)


def publish_direct_token_results(host, records):
    from ..token_creation_events import publish_token_creations

    for record, counters, results in records:
        publish_token_creations(host, (record,), reason=_TOKEN_REASON,
                                prepared_counters=counters, counter_results=results)
