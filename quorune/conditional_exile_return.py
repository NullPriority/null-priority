from __future__ import annotations

"""Conditional return movement over the canonical simultaneous zone owner.

Captured source departures supply one immediate return set independently of
triggered-ability placement. Return entry choices retain their own continuation
so the already-committed source movement is not repeated.
"""

from typing import Any, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from .conditional_exile_model import (
    ConditionalExileBinding, conditional_departure_destinations, conditional_departure_return_objects,
    conditional_source_remains,
)
from .continuous_effect_model import ContinuousObjectIdentity
from .errors import GameRuleError
from .zone_transitions import ZoneTransitionOwner
from .replacement.ordering import ReplacementChoiceRequired
from .aura import AuraEntryChoiceRequired
_DEFERRED_RETURNS: ContextVar[list[Any] | None] = ContextVar('conditional_cost_returns', default=None)


def _selected_exile_candidates(query, scope, actor):
    from .public_zone_moves import PublicZoneMoveObject
    from .semantic_choices.model import SemanticChoiceError

    source = query.resolution_source
    if source is None or source.object_id is None or source.logical_object_id is None:
        raise SemanticChoiceError("Conditional exile requires the original source identity")
    battlefield = query.objects(zones=("battlefield",), include_phased_out=True)
    if not any(row.object_id == source.object_id and row.logical_object_id == source.logical_object_id
               for row in battlefield):
        return ()
    return tuple(PublicZoneMoveObject.from_row(row) for row in sorted(battlefield, key=lambda row: row.ref)
                 if row.controller == actor and not row.phased_out
                 and scope.matches(card_object_id=row.object_id, source_object_id=source.object_id,
                                   types=row.types, subtypes=row.subtypes, token=row.token))


def prepare_selected_conditional_exile(effect, context):
    from .linked_exile_return_model import selected_conditional_exile_spec
    from .replacement.immutable import FrozenMap
    from .semantic_choices.model import (
        AutoContinue, ObjectChoice, SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
    )

    try:
        spec = selected_conditional_exile_spec(effect)
    except (ValueError, TypeError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("The original trigger controller chooses the conditional exile")
    candidates = _selected_exile_candidates(context.query, spec.selected_departure_scope, context.actor)
    if not candidates:
        return SemanticChoicePreparation(None, FrozenMap(effect),
            auto_continue=AutoContinue("No eligible objects to exile"))
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose any number of eligible permanents to exile until the source leaves the battlefield.",
            choice=ObjectChoice(field_name="objects", legal_refs=tuple(card.ref for card in candidates),
                zones=("battlefield",), minimum=0, maximum=len(candidates), optional=True,
                visibility="public", controller_relation="actor"),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_objects"}),
        ),
        continuation_effect=FrozenMap({**dict(effect), "_choice_actor": context.actor,
            "_selected_conditional_exile_candidates": [card.to_dict() for card in candidates]}),
    )


def complete_selected_conditional_exile(continuation, response, query):
    from .linked_exile_return_model import (
        LINKED_EXILE_RETURN_OPERATION, SELECTED_CONDITIONAL_EXILE_FIELD, SELECTED_EXILE_QUANTITY_KIND,
        SelectedConditionalExileScope, conditional_exile_soldier_token, selected_conditional_exile_spec,
    )
    from .public_zone_moves import PublicZoneMoveObject
    from .replacement.immutable import FrozenMap
    from .semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError

    effect = continuation.effect
    if set(effect) != {"op", SELECTED_CONDITIONAL_EXILE_FIELD, "_choice_actor", "_selected_conditional_exile_candidates"}:
        raise SemanticChoiceError("Selected conditional exile continuation is malformed")
    actor = effect["_choice_actor"]
    try:
        spec = selected_conditional_exile_spec({"op": effect["op"], SELECTED_CONDITIONAL_EXILE_FIELD: effect[SELECTED_CONDITIONAL_EXILE_FIELD]})
        saved = tuple(PublicZoneMoveObject.from_dict(value) for value in effect["_selected_conditional_exile_candidates"])
    except (ValueError, TypeError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    scope = spec.selected_departure_scope
    if (actor != continuation.semantic_frame.controller or actor not in query.active_seats
            or saved != _selected_exile_candidates(query, scope, actor)):
        raise SemanticChoiceError("The original controller or public choice incarnations changed")
    selection = response.get("objects", ())
    by_ref = {card.ref: card for card in saved}
    if (not isinstance(selection, (list, tuple)) or any(type(ref) is not str or ref not in by_ref for ref in selection)
            or len(selection) != len(set(selection))):
        raise SemanticChoiceError("Choose only distinct eligible public permanents")
    if not selection:
        return SemanticChoiceCompletion()
    shared = {"op": LINKED_EXILE_RETURN_OPERATION, "binding_id": scope.binding_id, "spec": spec.to_dict()}
    effects = [
        {**shared, "phase": "exile", "cards": [by_ref[ref].to_dict() for ref in selection]},
        {**shared, "phase": "return"},
    ]
    if scope is SelectedConditionalExileScope.OTHER_NONLAND_PERMANENTS_WITH_SOLDIERS:
        effects.append({**conditional_exile_soldier_token(),
            "quantity": {"kind": SELECTED_EXILE_QUANTITY_KIND, "schema_version": 1, "binding_id": scope.binding_id}})
    return SemanticChoiceCompletion(prepend_effects=tuple(FrozenMap(child) for child in effects))


_RUNTIME_SOURCE_FIELDS = frozenset({
    "stack_ref", "object_id", "logical_object_id", "card_ref",
    "duration_history", "duration_resolution_timestamp",
})


def conditional_exile_source(effect: Mapping[str,Any]) -> ContinuousObjectIdentity:
    source=effect.get('_runtime_source')
    if not isinstance(source,Mapping) or not set(source) <= _RUNTIME_SOURCE_FIELDS:
        raise GameRuleError('Conditional exile requires authoritative source context')
    try:return ContinuousObjectIdentity(source['object_id'],source['logical_object_id'])
    except (KeyError,ValueError) as exc:raise GameRuleError('Conditional exile source identity is unavailable') from exc


def retain_or_return_conditional_exile(
    host: Any, item: Any, binding_id: str, objects: Sequence[Any], effect: Mapping[str, Any], *, selected_scope=None,
):
    from .linked_exile_return_model import ExiledObjectIdentity, SelectedConditionalExileScope, CONDITIONAL_EXILE_CAST_VERSION
    if not objects:return []
    source=conditional_exile_source(effect)
    linked = selected_scope is SelectedConditionalExileScope.OTHER_NONTOKEN_CREATURES
    binding=ConditionalExileBinding(item.ref+':'+binding_id,source,
        ExiledObjectIdentity.decode_batch(objects),
        schema_version=2 if linked else 1, linked_scope=selected_scope if linked else None)
    # Validate the actor before storage and the live group before writing permissions.
    grants_cast = effect["spec"]["schema_version"] == CONDITIONAL_EXILE_CAST_VERSION
    if grants_cast and item.controller not in host.active_seats:
        raise GameRuleError("Conditional exile casting requires its original resolving controller")
    retained = conditional_source_remains(source, host.state.cards)
    if retained:
        ZoneTransitionOwner(host).remember_conditional_exile(binding)
    if grants_cast:
        from .rules.conditional_exile_cast import grant_conditional_exile_cast

        grant_conditional_exile_cast(host, item.controller, objects)
    if retained:
        return []
    return [card.ref for card in return_after_source_departures(host,(binding,),(source,))]


def conditional_cost_returns_pending() -> bool:
    return bool(_DEFERRED_RETURNS.get())


@contextmanager
def defer_conditional_cost_returns():
    """Keep native cost payment and stack placement in their existing owner."""
    waiting = []
    token = _DEFERRED_RETURNS.set(waiting)
    try:
        yield waiting
    finally:
        _DEFERRED_RETURNS.reset(token)


def return_deferred_source_departures(host: Any, waiting: Sequence[Any]) -> tuple[Any, ...]:
    bindings = tuple(binding for captured, _departures in waiting for binding in captured)
    departures = tuple(dict.fromkeys(source for _captured, departed in waiting for source in departed))
    return return_after_source_departures(host, bindings, departures) if bindings else ()


def finish_conditional_cost_returns(host: Any, waiting: Sequence[Any]) -> bool:
    parent=_DEFERRED_RETURNS.get()
    if parent is not None:
        if parent is waiting:raise GameRuleError('A current cost-return capture cannot finish itself')
        parent.extend(waiting)
        return bool(waiting)
    if not waiting:
        return False
    token = _DEFERRED_RETURNS.set(None)
    try:
        return_deferred_source_departures(host, waiting)
    except ConditionalReturnChoiceRequired as required:
        issue_conditional_return_choice(host, required)
        return True
    except ConditionalReturnAuraChoiceRequired as required:
        issue_conditional_aura_choice(host,required)
        return True
    finally:
        _DEFERRED_RETURNS.reset(token)
    return False


def commit_activation_with_conditional_returns(host: Any, proposal: Any, response: Mapping[str, Any]) -> None:
    from .rules.activation.commit import _commit_activation_costs_and_stack
    with defer_conditional_cost_returns() as waiting:
        result = _commit_activation_costs_and_stack(host,proposal,response)
    if finish_conditional_cost_returns(host,waiting) or result is True and not waiting or host._stabilize():
        return
    from .model import YieldPolicy
    host.turn_priority.retain_priority_after_action(proposal.seat)
    host.state.players[proposal.seat].yield_policy = YieldPolicy()


def commit_cast_with_conditional_returns(host: Any, proposal: Any, response: Mapping[str,Any]) -> None:
    from .rules.casting.commit import _commit_cast_costs_and_stack
    with defer_conditional_cost_returns() as waiting:
        during_resolution=_commit_cast_costs_and_stack(host,proposal,response)
    if finish_conditional_cost_returns(host,waiting) or during_resolution or host._stabilize():return
    host.turn_priority.retain_priority_after_action(proposal.seat)


def issue_conditional_return_choice(host: Any, required: 'ConditionalReturnChoiceRequired', completed_choice=None) -> None:
    from .replacement.ordering import replacement_choice_payload
    chooser = required.pending.choice.chooser
    host.permissions.issue(kind='replacement.order',role='pilot',actors=[chooser],allowed_actions=['choose'],
        payload_by_actor={chooser:replacement_choice_payload(required.pending,required.effects)},
        continuation={'replacement_resume_kind':'conditional_return',
            'conditional_bindings':[binding.to_dict() for binding in required.bindings],
            'conditional_departures':[source.to_dict() for source in required.departed_sources],
            'conditional_aura_targets':dict(required.aura_targets),
            'completed_choice':completed_choice,
            'replacement_selections':list(required.selections),'replacement_batch':required.batch.to_dict(),
            'replacement_effects':[effect.to_dict() for effect in required.effects]})


def decode_conditional_return(continuation_type, value, batch, effects):
    from .replacement.immutable import FrozenMap
    from .replacement.model import ReplacementEffectError
    from .replacement.replay import _decode_combat_selections
    try:
        bindings=tuple(ConditionalExileBinding.from_dict(item) for item in value['conditional_bindings'])
        departures=tuple(ContinuousObjectIdentity.from_dict(item) for item in value['conditional_departures'])
        if not bindings or not departures or any(binding.source not in departures for binding in bindings):
            raise ValueError('Conditional return bindings differ from specified departures')
        destinations = conditional_departure_destinations(bindings, departures)
        seen = set()
        for event in batch.events:
            if event.affected_object is None:
                raise ValueError('Conditional return must move a retained object')
            oid = event.affected_object.object_id
            destination = destinations.get((oid, event.payload.get('logical_object_id')))
            if destination is None or oid in seen:
                raise ValueError('Conditional return changed or repeated the original exile incarnation')
            seen.add(oid)
            if (event.kind != 'zone.change' or event.payload.get('origin') != 'exile'
                    or event.payload.get('destination') != destination):
                raise ValueError('Conditional return continuation has an invalid movement')
        if not seen:
            raise ValueError('Conditional return has no retained movements')
        targets=value['conditional_aura_targets']
        if not isinstance(targets,Mapping) or set(targets)-seen or any(type(ref) is not str or not ref for ref in targets.values()):
            raise ValueError('Conditional return Aura selections are malformed')
        if _is_resolution_parent(value['completed_choice']):
            if not _has_owner_hand_return(bindings):
                raise ValueError('Resolution parent requires an owner-hand return')
            _decode_resolution_parent(value['completed_choice'])
        elif value['completed_choice'] is not None:
            from .semantic_choices.completed_choice import decode_remaining_completion
            decode_remaining_completion(value['completed_choice'])
    except (TypeError,ValueError,KeyError) as exc:
        raise ReplacementEffectError(str(exc)) from exc
    return continuation_type(batch=batch,effects=effects,resume_kind='conditional_return',
        effect=FrozenMap({'bindings':[item.to_dict() for item in bindings],
            'departures':[item.to_dict() for item in departures], 'aura_targets':dict(value['conditional_aura_targets']),
            'completed_choice':value['completed_choice']}),
        replacement_selections=_decode_combat_selections(value))


def resume_conditional_return(host: Any, restored: Any, selection: Any) -> None:
    from .replacement.immutable import thaw_value
    values=restored.thaw_effect()
    parent = values['completed_choice']
    if _is_resolution_parent(parent):
        _validate_resolution_parent(host, parent)
    elif parent is not None:
        from .semantic_choices.completed_choice import validate_completed_choice_parent
        validate_completed_choice_parent(host,values['completed_choice'])
    bindings=tuple(ConditionalExileBinding.from_dict(item) for item in values['bindings'])
    departures=tuple(ContinuousObjectIdentity.from_dict(item) for item in values['departures'])
    try:
        return_after_source_departures(host,bindings,departures,
            replacement_selections=tuple(thaw_value(item) for item in restored.replacement_selections)+(selection,),
            aura_target_refs=values['aura_targets'], expected_events=restored.batch.events)
    except ConditionalReturnChoiceRequired as required:
        issue_conditional_return_choice(host,required,values['completed_choice'])
        return
    except ConditionalReturnAuraChoiceRequired as required:
        issue_conditional_aura_choice(host,required,values['completed_choice'])
        return
    if _is_resolution_parent(parent):
        host._continue_resolution(stack_ref=parent['stack_ref'], effects=parent['remaining'],
            destination=parent['destination'], note=parent['note'], instruction_pointer=parent['instruction_pointer'] + 1)
    elif parent is not None:
        from .semantic_choices.completed_choice import resume_completed_choice
        resume_completed_choice(host,values['completed_choice'])
    elif not host._stabilize():
        host._grant_priority(host.state.active_player)


def issue_conditional_aura_choice(host: Any, required: Any, parent: Mapping[str, Any] | None = None) -> None:
    plan=required.plan
    from .aura.model import SimpleEnchantSpec, enchant_spec_to_dict
    from .enchant_spec import AuraEnchantSubject, TypedEnchantSpec
    player=bool(isinstance(plan.spec,TypedEnchantSpec) and plan.spec.subject is AuraEnchantSubject.PLAYER)
    refs=list(plan.legal_target_refs)
    host.permissions.issue(kind='aura.entry',role='pilot',actors=[plan.controller],allowed_actions=['choose'],
        payload_by_actor={plan.controller:{'aura':host.state.cards[plan.source_object_id].ref,
            'prompt':'Choose a legal subject for this Aura to enchant.',
            'target_schema':{**plan.spec.target_schema(),'legal_refs':refs},
            'legal_actions':[{'id':'choose','action':'choose','choice_schema':{'aura_target':{
                'type':'seat' if player else 'object_ref','required':True,
                ('legal_seats' if player else 'legal_refs'):refs}}}]}},
        continuation={'schema_version':1,'conditional_aura_return':True,
            'source_object_id':plan.source_object_id,'source_logical_object_id':plan.source_logical_object_id,
            'controller':plan.controller,'spec':plan.spec.to_dict() if isinstance(plan.spec,SimpleEnchantSpec) else enchant_spec_to_dict(plan.spec),
            'advertised_targets':refs,'bindings':[item.to_dict() for item in required.bindings],
            'departures':[item.to_dict() for item in required.departed_sources],
            'selections':list(required.selections),'aura_targets':required.aura_targets,'parent':dict(parent) if parent else None})


def resume_conditional_aura_choice(host: Any, decision: Any, *, error_type: type[Exception]) -> None:
    from .aura import legal_aura_target_refs
    from .aura.model import SimpleEnchantSpec, enchant_spec_from_dict
    data=decision.continuation
    expected={'schema_version','conditional_aura_return','source_object_id','source_logical_object_id','controller',
        'spec','advertised_targets','bindings','departures','selections','aura_targets','parent'}
    if set(data)!=expected or type(data['schema_version']) is not int or data['schema_version']!=1 or data['conditional_aura_return'] is not True:
        raise error_type('Conditional Aura return continuation is malformed')
    try:
        bindings=tuple(ConditionalExileBinding.from_dict(item) for item in data['bindings'])
        departures=tuple(ContinuousObjectIdentity.from_dict(item) for item in data['departures'])
        held={identity.object_id:identity for binding in bindings for identity in binding.objects}
        if not bindings or not departures or any(binding.source not in departures for binding in bindings):
            raise ValueError('Conditional Aura source departures changed')
        aura=host.state.cards.get(data['source_object_id'])
        matching=[
            (binding,identity)
            for binding in bindings for identity in binding.objects
            if identity.object_id==data['source_object_id']
            and identity.logical_object_id==data['source_logical_object_id']
        ]
        if (not matching or aura is None
                or any(identity.ref!=aura.ref or binding.return_destination!='battlefield'
                       for binding,identity in matching)):
            raise ValueError('Conditional Aura is outside the retained return set')
        if not isinstance(data['aura_targets'],Mapping) or set(data['aura_targets'])-set(held) or any(type(ref) is not str or not ref for ref in data['aura_targets'].values()):
            raise ValueError('Conditional Aura subject map is malformed')
        if data['parent'] is not None and not isinstance(data['parent'],Mapping):
            raise ValueError('Conditional Aura parent is malformed')
    except (KeyError,TypeError,ValueError) as exc:raise error_type(str(exc)) from exc
    if data['parent'] is not None and data['parent'].get('kind') in {'completed_semantic_choice','prepared_semantic_request'}:
        from .semantic_choices.completed_choice import decode_remaining_completion
        continuation,_actor,_response,_completion=decode_remaining_completion(data['parent'])
        item=next((item for item in host.state.stack if item.ref==continuation.stack_ref),None)
        if item is None:raise error_type('Completed conditional Aura choice parent disappeared')
        host._validate_semantic_frame(continuation.semantic_frame.to_dict(),item)
    if _is_resolution_parent(data['parent']):
        _validate_resolution_parent(host, data['parent'])
    elif data['parent'] is not None and data['parent'].get('kind') not in {'completed_semantic_choice','prepared_semantic_request'}:
        parent=data['parent']
        if not isinstance(parent,Mapping) or set(parent)!={'stack_ref','remaining','destination','note','instruction_pointer','semantic_frame'}:
            raise error_type('Conditional Aura return parent frame is malformed')
        item=next((value for value in host.state.stack if value.ref==parent['stack_ref']),None)
        if item is None:raise error_type('Conditional Aura return parent disappeared')
        frame={**dict(parent['semantic_frame']),'pending_choice_id':decision.decision_id}
        host._validate_semantic_frame(frame,item)
    aura=host.state.cards.get(data['source_object_id']);actor=decision.actors[0]
    if aura is None or aura.zone!='exile' or aura.logical_object_id!=data['source_logical_object_id'] or actor!=data['controller']:
        raise error_type('Conditional Aura return identity or controller changed')
    spec=SimpleEnchantSpec.from_dict(data['spec']) if 'object_kind' in data['spec'] else enchant_spec_from_dict(data['spec'])
    selected=decision.responses[actor].get('aura_target')
    if selected not in data['advertised_targets'] or selected not in legal_aura_target_refs(host,aura,spec,controller=actor,as_target=False):
        raise error_type('Conditional Aura return subject is no longer legal')
    targets={**data['aura_targets'],aura.object_id:selected}
    try:
        return_after_source_departures(host,bindings,departures,replacement_selections=data['selections'],aura_target_refs=targets)
    except ConditionalReturnAuraChoiceRequired as required:
        issue_conditional_aura_choice(host,required,data['parent']);return
    except ConditionalReturnChoiceRequired as required:
        if _is_resolution_parent(data['parent']) or (
                data['parent'] is not None and data['parent'].get('kind') in {'completed_semantic_choice','prepared_semantic_request'}):
            issue_conditional_return_choice(host,required,data['parent'])
        elif data['parent'] is not None:
            parent=data['parent'];item=next(value for value in host.state.stack if value.ref==parent['stack_ref'])
            if issue_owner_hand_return_resolution(host, item, required, remaining=parent['remaining'],
                    destination=parent['destination'], note=parent['note'],
                    instruction_pointer=parent['instruction_pointer']):
                return
            from .replacement_decisions import issue_replacement_order_choice
            issue_replacement_order_choice(host,item=item,effect=required.return_effect(),remaining=parent['remaining'],
                destination=parent['destination'],note=parent['note'],instruction_pointer=parent['instruction_pointer'],required=required)
        else:issue_conditional_return_choice(host,required)
        return
    if data['parent'] is not None:
        parent=data['parent']
        if parent.get('kind') in {'completed_semantic_choice','prepared_semantic_request'}:
            from .semantic_choices.completed_choice import resume_completed_choice
            resume_completed_choice(host,parent)
        else:host._continue_resolution(stack_ref=parent['stack_ref'],effects=parent['remaining'],
            destination=parent['destination'],note=parent['note'],instruction_pointer=parent['instruction_pointer']+1)
    elif not host._stabilize():host._grant_priority(host.state.active_player)


class ConditionalReturnChoiceRequired(ReplacementChoiceRequired):
    """The source departure committed; only its subsequent return is waiting."""

    def __init__(self, required: ReplacementChoiceRequired, bindings, departed_sources, selections):
        super().__init__(batch=required.batch, effects=required.effects, pending=required.pending)
        self.bindings = tuple(bindings)
        self.departed_sources = tuple(departed_sources)
        self.selections = tuple(selections)
        self.aura_targets = {}
        self.return_objects = {}

    def return_effect(self) -> dict[str, Any]:
        from .linked_exile_return_model import LinkedExileReturnSpec
        identities = self.return_objects
        return {'op': 'return_linked_exiled_objects', 'objects': [value.to_dict() for value in identities.values()],
            'spec': LinkedExileReturnSpec().to_dict(), '_replacement_selections': list(self.selections),
            **({'_aura_target_refs':dict(self.aura_targets)} if self.aura_targets else {})}


def _has_owner_hand_return(bindings) -> bool:
    return any(binding.return_destination == 'hand' for binding in bindings)


def _is_resolution_parent(parent) -> bool:
    return isinstance(parent, Mapping) and parent.get('kind') == 'conditional_return_resolution'


def _decode_resolution_parent(parent):
    if (set(parent) != {'kind', 'stack_ref', 'remaining', 'destination', 'note', 'instruction_pointer', 'semantic_frame'}
            or not isinstance(parent['remaining'], (tuple, list))
            or any(not isinstance(effect, Mapping) for effect in parent['remaining'])
            or not isinstance(parent['semantic_frame'], Mapping)
            or type(parent['stack_ref']) is not str or not parent['stack_ref']
            or type(parent['instruction_pointer']) is not int or parent['instruction_pointer'] < 0):
        raise ValueError('Conditional hand return lost its resolving continuation')
    return parent


def _validate_resolution_parent(host, parent):
    parent = _decode_resolution_parent(parent)
    item = next((item for item in host.state.stack if item.ref == parent['stack_ref']), None)
    if item is None or item.context.get('currently_resolving') is not True:
        raise GameRuleError('Conditional hand return parent stopped resolving')
    host._validate_semantic_frame(parent['semantic_frame'], item)


def issue_owner_hand_return_resolution(host, item, required, *, remaining, destination, note, instruction_pointer):
    if not _has_owner_hand_return(required.bindings):
        return False
    issue_conditional_return_choice(host, required, _decode_resolution_parent({
        'kind': 'conditional_return_resolution', 'stack_ref': item.ref, 'remaining': list(remaining),
        'destination': destination, 'note': note, 'instruction_pointer': instruction_pointer,
        'semantic_frame': host._semantic_frame(item, instruction_pointer=instruction_pointer),
    }))
    return True


class ConditionalReturnAuraChoiceRequired(AuraEntryChoiceRequired):
    def __init__(self, required, bindings, departures, selections, aura_targets):
        super().__init__(required.plan)
        self.bindings=tuple(bindings);self.departed_sources=tuple(departures)
        self.selections=tuple(selections);self.aura_targets=dict(aura_targets)


@dataclass(slots=True)
class _DepartureChoice:
    host: Any
    required: ConditionalReturnChoiceRequired | ConditionalReturnAuraChoiceRequired | None = None


_DEPARTURE_CHOICE: ContextVar[_DepartureChoice | None] = ContextVar("conditional_departure_choice", default=None)


@contextmanager
def finish_departure_before_return_choice(host: Any):
    """Keep automatic returns in event order, but finish CR 800.4a before offering a choice."""
    pending = _DepartureChoice(host)
    token = _DEPARTURE_CHOICE.set(pending)
    try:
        yield
    finally:
        _DEPARTURE_CHOICE.reset(token)
    if pending.required is not None and not host.state.game_over:
        if isinstance(pending.required, ConditionalReturnAuraChoiceRequired):
            issue_conditional_aura_choice(host, pending.required)
        else:
            issue_conditional_return_choice(host, pending.required)


def conditional_return_choice_pending(decision: Any) -> bool:
    if decision is None:
        return False
    if decision.kind == "replacement.order":
        return decision.continuation.get("replacement_resume_kind") == "conditional_return"
    return decision.kind == "aura.entry" and decision.continuation.get("conditional_aura_return") is True


def return_from_departure_snapshots(host: Any, snapshots: Sequence[tuple[Any, Any]]) -> tuple[Any, ...]:
    """Use captured instructions after all members of one zone event commit."""
    from .phasing import return_held_phasing_after_departures

    # Check each instruction against its own snapshot before releasing any
    # phase group. Membership in the union cannot detect swapped sources.
    sources = {}
    collected = []
    for card, departure in snapshots:
        if departure.origin != 'battlefield':
            if departure.conditional_returns:
                raise GameRuleError("Only battlefield departures carry conditional returns")
            continue
        source = ContinuousObjectIdentity(card.object_id, departure.logical_object_id)
        if card.object_id in sources:
            raise GameRuleError("Repeated battlefield departure in one movement")
        sources[card.object_id] = source
        for binding in departure.conditional_returns:
            if not isinstance(binding, ConditionalExileBinding) or binding.source != source:
                raise GameRuleError("Conditional return does not match its departure")
            collected.append(binding)
    departures = tuple(sources.values())
    bindings = tuple(collected)
    if bindings and any(conditional_source_remains(source, host.state.cards) for source in departures):
        raise GameRuleError("Conditional return requires a committed source departure")
    if bindings:
        try:
            conditional_departure_destinations(bindings, departures)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    return_held_phasing_after_departures(host, departures)
    from .rules.etb_hand_exile_until_ltb import return_single_duration_hand_after_departures

    return_single_duration_hand_after_departures(host, snapshots)
    if not bindings:
        return ()
    waiting = _DEFERRED_RETURNS.get()
    if waiting is not None:
        waiting.append((bindings,departures))
        return ()
    try:
        return return_after_source_departures(host, bindings, departures)
    except (ConditionalReturnChoiceRequired, ConditionalReturnAuraChoiceRequired) as required:
        pending = _DEPARTURE_CHOICE.get()
        if pending is None or pending.host is not host or pending.required is not None:
            raise
        pending.required = required
        return ()


def return_after_source_departures(
    host: Any, bindings: Sequence[ConditionalExileBinding],
    departed_sources: Sequence[ContinuousObjectIdentity], *,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    aura_target_refs: Mapping[str, str] | None = None,
    expected_events: Sequence[Any] | None = None,
) -> tuple[Any, ...]:
    """Commit the second one-shot effect after actual specified departures."""
    try:
        cards = conditional_departure_return_objects(bindings, departed_sources, host.state.cards)
        by_stay = conditional_departure_destinations(bindings, departed_sources)
        destinations = {card.object_id: by_stay[card.object_id, card.logical_object_id] for card in cards}
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if any(conditional_source_remains(source, host.state.cards) for source in departed_sources):
        raise GameRuleError('Conditional return requires a committed source departure')
    from .conditional_exile_model import conditional_return_objects
    from .linked_exile_return import owner_front_return_entries
    from .rules.replacing_linked_exile import belongs_to_replacing_exile

    front_ids = {card.object_id for binding in bindings if binding.source in departed_sources and belongs_to_replacing_exile(binding)
                 for card in conditional_return_objects(binding, host.state.cards)}
    front_cards, entry_faces = owner_front_return_entries(
        host, (card for card in cards if card.object_id in front_ids),
    )
    allowed = {card.object_id for card in front_cards}
    cards = tuple(card for card in cards if card.object_id not in front_ids or card.object_id in allowed)
    if expected_events is not None:
        # Matching each retained event individually cannot detect an omitted
        # sibling. Never apply positional choices to a different return set.
        expected = tuple((event.affected_object.object_id, event.payload.get("logical_object_id"),
                          event.payload.get("destination")) for event in expected_events)
        actual = tuple((card.object_id, card.logical_object_id, destinations[card.object_id])
                       for card in cards)
        if not expected:
            raise GameRuleError("Conditional return movements changed during the choice")
        actual_set = set(actual)
        expected_set = set(expected)
        actual_filtered = tuple(row for row in actual if row in expected_set)
        if actual_filtered != expected:
            raise GameRuleError("Conditional return movements changed during the choice")
        extras = [row for row in actual if row not in expected_set]
        if extras:
            chosen_auras = set(aura_target_refs or ())
            type_parts_fn = getattr(host, "_type_parts", None)
            effective_fn = getattr(host, "_effective_card_data", None)
            for oid, _lid, dest in extras:
                card = host.state.cards.get(oid)
                if card is not None and callable(type_parts_fn) and callable(effective_fn):
                    subtypes = type_parts_fn(str(effective_fn(card).get("type_line") or ""))[1]
                else:
                    subtypes = ()
                if dest != "battlefield" or "aura" not in subtypes or oid in chosen_auras:
                    raise GameRuleError("Conditional return movements changed during the choice")
    if not cards:
        return ()
    controllers = {card.object_id: card.owner for card in cards}
    if any(owner not in host.active_seats for owner in controllers.values()):
        raise GameRuleError('Conditional return owner is unavailable')
    if aura_target_refs and any(destinations.get(oid) != 'battlefield' for oid in aura_target_refs):
        raise GameRuleError('Aura return choices apply only to battlefield returns')
    try:
        return tuple(ZoneTransitionOwner(host).move_cards_simultaneously(
            tuple((card.object_id, destinations[card.object_id]) for card in cards),
            reason='conditional exile source left the battlefield',
            destination_controllers={key: value for key, value in controllers.items()
                                     if destinations[key] == 'battlefield'},
            replacement_selections=replacement_selections,
            aura_target_refs=aura_target_refs, entry_faces=entry_faces,
        ))
    except ReplacementChoiceRequired as required:
        pending=ConditionalReturnChoiceRequired(required, bindings, departed_sources, replacement_selections)
        pending.aura_targets=dict(aura_target_refs or {})
        from .linked_exile_return_model import ExiledObjectIdentity
        pending.return_objects={card.object_id:ExiledObjectIdentity(card.object_id,card.ref,card.logical_object_id) for card in cards}
        raise pending from required
    except AuraEntryChoiceRequired as required:
        raise ConditionalReturnAuraChoiceRequired(required,bindings,departed_sources,replacement_selections,aura_target_refs or {}) from required
