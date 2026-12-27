from __future__ import annotations

"""Scoped order selection while the original resolving effect is retried."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from .composition_order_model import (
    ORDERED_EXILE_REQUEST_VERSION, ORDERED_SACRIFICE_REQUEST_VERSION,
    CompositionOrderRequest, CompositionOrderChoiceRequired,
)
from .errors import GameRuleError
from .replacement.immutable import FrozenMap
from .zone_trigger_events import ZoneTransitionKind

_ACTOR:ContextVar[str|None]=ContextVar('composition_effect_actor',default=None)
_SELECTION:ContextVar[object]=ContextVar('composition_selected_order',default=None)


@contextmanager
def composition_resolution_actor(actor):
    token=_ACTOR.set(actor)
    try:yield
    finally:_ACTOR.reset(token)


@contextmanager
def selected_composition_order(request,refs):
    request.validate_order(refs)
    token=_SELECTION.set((request,tuple(refs)))
    try:yield
    finally:_SELECTION.reset(token)


def resolve_composition_departure(owner,object_id,destination,*,reason,position='top',
        replacement_selections=(),transition_kind=ZoneTransitionKind.ORDINARY,prepared_replacement=None,
        damage_clears=()):
    from .composition_departure_commit import (
        commit_prepared_composition_departures, prepare_single_composition_batch,
    )

    actor = _ACTOR.get()
    if actor is None:
        raise GameRuleError('Composition departure has no represented resolving-effect actor')
    batch = prepare_single_composition_batch(
        owner, object_id, destination, actor=actor, reason=reason, position=position,
        replacement_selections=replacement_selections, transition_kind=transition_kind,
        prepared_replacement=prepared_replacement,
    )
    selection = _SELECTION.get()
    choices = batch.request.decisions if batch is not None else ()
    if not choices:
        if selection is not None:
            raise GameRuleError('Composition selection no longer matches a physical order')
        if batch is None:
            return ()
        return commit_prepared_composition_departures(owner, batch.with_orders(()), damage_clears=damage_clears)

    subject = batch.request.subjects[0]
    chooser = choices[0][0][0]
    # Preserve existing wire versions. Only split ordering principals need the batch on the wire.
    if subject.component_ordering_actors or choices != batch.request.choices:
        request = CompositionOrderRequest(
            subject.card_state, destination, actor, chooser, reason, subject.position,
            transition_kind.value, 4, subject.destination, chooser, batch_request=batch.request,
        )
    else:
        default = subject.card_state['owner'] if destination in ('graveyard','library','hand','command') else actor
        changed = subject.destination != destination or chooser != default
        version = 3 if subject.component_destinations else 2 if changed else 1
        request = CompositionOrderRequest(
            subject.card_state, destination, actor, chooser, reason, subject.position, transition_kind.value,
            version, subject.destination if version > 1 else None, chooser if version > 1 else None,
            subject.component_destinations,
        )

    if selection is None:
        raise CompositionOrderChoiceRequired(request)
    selected, refs = selection
    original = (replace(selected, chooser=chooser, ordering_actor=chooser, orders=())
                if selected.schema_version == 4 else selected)
    if original != request:
        raise GameRuleError('Composition selection belongs to a different or stale departure')
    selected.validate_order(refs)
    orders = (*selected.orders, tuple(refs))
    if len(orders) < len(choices):
        next_actor = choices[len(orders)][0][0]
        raise CompositionOrderChoiceRequired(
            replace(request, chooser=next_actor, ordering_actor=next_actor, orders=orders),
        )
    # Keep choices in player order until commit. Projecting IDs here would reverse bottom twice.
    return commit_prepared_composition_departures(owner, batch.with_responses(orders), damage_clears=damage_clears)


def resolve_composition_departure_batch(owner,changes,*,reason,replacement_selections,transition_kinds,
        prepared_replacements,damage_clears=(),command_return=None):
    from .zone_trigger_events import normalized_transition_kind_map
    from .composition_state_based_order import take_prepared_composition_departures
    from .composition_departure_commit import commit_prepared_composition_departures
    kinds=normalized_transition_kind_map(changes,transition_kinds)
    if command_return is not None:
        from .composition_departure_batch import prepare_composition_departure_batch

        if (_SELECTION.get() is not None or damage_clears or kinds or replacement_selections
                or prepared_replacements is not None):
            raise GameRuleError("A command return cannot consume an existing physical choice")
        batch = prepare_composition_departure_batch(
            owner, changes, reason=reason, command_return=command_return,
        )
        if batch.request.decisions:
            raise GameRuleError("Direct command return cannot silently assign a sticker successor")
        return list(commit_prepared_composition_departures(owner, batch.with_orders(())))
    physical=take_prepared_composition_departures(changes,reason,kinds,prepared_replacements)
    if physical is not None:
        return list(commit_prepared_composition_departures(owner,physical,damage_clears=damage_clears))
    if len(changes)!=1:raise GameRuleError('Composed multi-object batches require their represented group continuation')
    object_id,destination=changes[0]
    return list(resolve_composition_departure(owner,object_id,destination,reason=reason,
        replacement_selections=replacement_selections,transition_kind=kinds.get(object_id,ZoneTransitionKind.ORDINARY),
        prepared_replacement=(prepared_replacements or {}).get(object_id),damage_clears=damage_clears))


def resolve_ordered_sacrifice_batch(owner, object_ids, *, actor, reason, replacement_selections=()):
    """Collect physical arrival orders before committing a resolving sacrifice batch."""
    from .composition_departure_batch import prepare_composition_departure_batch
    from .composition_departure_commit import commit_prepared_composition_departures
    from .semantic_runtime.zone_replacements import prepare_zone_change_replacement_batch
    from .zone_transition_model import filter_prohibited_sacrifice_transitions

    if actor != _ACTOR.get():
        raise GameRuleError('Ordered sacrifice requires its resolving-effect actor')
    changes, kinds = filter_prohibited_sacrifice_transitions(
        owner.state, tuple((oid, 'graveyard') for oid in object_ids),
        {oid: ZoneTransitionKind.SACRIFICE for oid in object_ids},
    )
    if not changes:
        return ()
    replacements = prepare_zone_change_replacement_batch(
        owner.host, changes, transition_kinds=kinds, selections=replacement_selections, error_type=GameRuleError,
    )
    batch = prepare_composition_departure_batch(
        owner, changes, actor=actor, reason=reason, transition_kinds=kinds,
        prepared_replacements=replacements, ordered_sacrifice=True,
    )
    choices = batch.request.decisions
    selection = _SELECTION.get()
    if not choices:
        if selection is not None:
            raise GameRuleError('The ordered sacrifice no longer matches the offered departure')
        return commit_prepared_composition_departures(owner, batch.with_orders(()))

    anchor = batch.request.subjects[0]
    chooser = choices[0][0][0]
    request = CompositionOrderRequest(
        anchor.card_state, anchor.requested_destination, actor, chooser, reason, anchor.position,
        anchor.transition_kind, ORDERED_SACRIFICE_REQUEST_VERSION, anchor.destination, chooser,
        batch_request=batch.request,
    )
    if selection is None:
        raise CompositionOrderChoiceRequired(request)
    saved, refs = selection
    if replace(saved, chooser=chooser, ordering_actor=chooser, orders=()) != request:
        raise GameRuleError('The ordered sacrifice no longer matches the offered departure')
    orders = (*saved.orders, tuple(refs))
    if len(orders) < len(choices):
        next_owner = choices[len(orders)][0][0]
        raise CompositionOrderChoiceRequired(
            replace(request, chooser=next_owner, ordering_actor=next_owner, orders=orders),
        )
    return commit_prepared_composition_departures(owner, batch.with_responses(orders))


def resolve_ordered_exile_batch(owner, object_ids, *, actor, reason, replacement_selections=()):
    """Commit one composed and ordinary exile batch after its physical order choices."""
    from .composition_departure_commit import commit_prepared_composition_departures

    batch = prepare_ordered_exile_batch(
        owner, object_ids, actor=actor, reason=reason, replacement_selections=replacement_selections,
    )
    return commit_prepared_composition_departures(owner, batch)


def prepare_ordered_exile_batch(owner, object_ids, *, actor, reason, replacement_selections=()):
    """Seal all replacements and physical choices before any permanent leaves."""
    from .composition_departure_batch import prepare_composition_departure_batch
    from .semantic_runtime.zone_replacements import prepare_zone_change_replacement_batch

    changes = tuple((oid, "exile") for oid in object_ids)
    prepared = prepare_zone_change_replacement_batch(
        owner.host, changes, selections=replacement_selections, error_type=GameRuleError,
    )
    batch = prepare_composition_departure_batch(
        owner, changes, actor=actor, reason=reason, prepared_replacements=prepared,
    )
    choices = batch.request.decisions
    selection = _SELECTION.get()
    if not choices:
        if selection is not None:
            raise GameRuleError("The ordered exile no longer matches the offered departure")
        return batch.with_orders(())
    anchor = batch.request.subjects[0]
    chooser = choices[0][0][0]
    request = CompositionOrderRequest(
        anchor.card_state, anchor.requested_destination, actor, chooser, reason, anchor.position,
        anchor.transition_kind, ORDERED_EXILE_REQUEST_VERSION, anchor.destination, chooser,
        batch_request=batch.request,
    )
    if selection is None:
        raise CompositionOrderChoiceRequired(request)
    saved, refs = selection
    if replace(saved, chooser=chooser, ordering_actor=chooser, orders=()) != request:
        raise GameRuleError("The ordered exile no longer matches the offered departure")
    orders = (*saved.orders, tuple(refs))
    if len(orders) < len(choices):
        chooser = choices[len(orders)][0][0]
        raise CompositionOrderChoiceRequired(replace(request, chooser=chooser, ordering_actor=chooser, orders=orders))
    return batch.with_responses(orders)


def _matches_chosen_owner_library_move(host, item, program, retained, instruction_pointer, request):
    from .public_zone_moves import OWNER_LIBRARY_POSITION_OPERATION
    from .rules.owner_library_position_shapes import owner_library_position_node_capabilities

    if (instruction_pointer != 1 or not program.effects or request.destination != 'library'
            or request.position not in {'top', 'bottom'} or request.transition_kind != 'ordinary'
            or request.actor != item.controller):
        return False
    required = owner_library_position_node_capabilities(
        effects=(program.effects[0],), target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required or not set(required) <= set(program.capability_dependencies):
        return False
    ref = request.root_state['ref']
    if retained != {'op': 'move', 'card': ref, 'destination': 'library', 'position': request.position}:
        return False
    original = host._semantic_value(program.effects[0], item)
    if original != {'op': OWNER_LIBRARY_POSITION_OPERATION, 'schema_version': 1,
                    'card': ref, 'player': request.root_state['owner']}:
        return False
    request.validate_current(host.state)
    return True


def validate_original_composition_effect(host,item,effect,instruction_pointer,request):
    from .card_overrides import normalize_game_record_v3_effect
    program=host.semantics.get(item.semantic_key)
    if (program is None and not item.semantic_key and item.kind == 'triggered_ability'
            and type(instruction_pointer) is int and instruction_pointer == 0
            and request.schema_version == ORDERED_SACRIFICE_REQUEST_VERSION
            and request.actor == item.controller and request.transition_kind == 'sacrifice'
            and item.context.get('currently_resolving') is True
            and host.state.stack and host.state.stack[-1].ref == item.ref):
        from .rules.combat_departure import COHORT, CONTROL, DUE, HAND

        retained = {k: v for k, v in effect.items() if k != '_replacement_selections'}
        scheduled = item.context.get('dynamic_effects') or ()
        if (set(retained) == {'op', DUE, 'subjects'} and retained['op'] == 'reanimate'
                and retained[DUE] in (COHORT, CONTROL, HAND) and len(scheduled) == 1
                and FrozenMap(scheduled[0]) == FrozenMap(retained)
                and all(any(subject.card_state['object_id'] == recorded['object_id']
                            and subject.card_state['ref'] == recorded['ref']
                            and subject.card_state['zone_change_counter'] == recorded['zone_change_counter']
                            for recorded in retained['subjects'])
                        for subject in request.batch_request.subjects)):
            request.validate_current(host.state)
            return
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or type(instruction_pointer) is not int or instruction_pointer<0):
        raise GameRuleError('Composition ordering requires its current trusted parent instruction')
    if request.schema_version == ORDERED_EXILE_REQUEST_VERSION:
        from .rules import exile_count_reveal

        if exile_count_reveal.IMMEDIATE_FIELD in effect:
            exile_count_reveal.validate_exile_order(host, item, program, effect, instruction_pointer, request)
            return
        from .rules.laezels_acrobatics import validate_composed_exile_order

        validate_composed_exile_order(host, item, program, effect, instruction_pointer, request)
        return
    retained={key:value for key,value in effect.items() if key!='_replacement_selections'}
    if instruction_pointer < len(program.effects):
        expected=normalize_game_record_v3_effect(host._semantic_value(program.effects[instruction_pointer],item))
        if FrozenMap(expected)==FrozenMap(retained):
            return
    from .rules.linked_exile_characteristics import matches_optional_exile_order

    if matches_optional_exile_order(host, item, program, retained, instruction_pointer, request):
        return
    # This registered owner choice inserts its single move before the next instruction.
    if _matches_chosen_owner_library_move(host,item,program,retained,instruction_pointer,request):
        return
    raise GameRuleError('Composition parent effect does not match its trusted instruction')


def issue_composition_order_choice(host,item,required,original_effect,remaining,destination,note,instruction_pointer):
    validate_original_composition_effect(host,item,original_effect,instruction_pointer,required.request)
    host._begin_registered_semantic_choice(item=item,
        effect={'op':'composition_departure_order','player':required.request.chooser,
            'request':required.request.to_dict(),'original_effect':dict(original_effect)},
        remaining=remaining,destination=destination,note=note,instruction_pointer=instruction_pointer)


def suspend_composition_completion(host,item,continuation,completion,index,intent,required):
    from .semantic_runtime.composition_intent import ResumeCompositionOrderIntent
    if (not isinstance(intent,ResumeCompositionOrderIntent) or index!=0 or len(completion.intents)!=1
            or completion.prepend_effects or completion.repeat_effect is not None
            or continuation.effect.get('op')!='composition_departure_order'):
        raise GameRuleError('Physical ordering can suspend only its exact single resumed instruction')
    issue_composition_order_choice(host,item,required,intent.original_effect,continuation.remaining,
        continuation.destination,continuation.note,continuation.semantic_frame.instruction_pointer)
    return False


def resume_composition_order(host,intent):
    from .semantic_runtime import default_semantic_interpreter,execute_intent_plan
    from .semantic_runtime.context import semantic_source_context
    request=intent.request;request.validate_current(host.state)
    frame=intent.semantic_frame
    item=next((item for item in host.state.stack if item.ref==frame['stack_object']),None)
    if item is None or item.controller!=request.actor:raise GameRuleError('Composition ordering parent controller changed')
    host._validate_semantic_frame(frame,item)
    validate_original_composition_effect(host,item,intent.original_effect,frame['instruction_pointer'],request)
    with composition_resolution_actor(request.actor),selected_composition_order(request,intent.ordered_refs):
        if request.schema_version == ORDERED_EXILE_REQUEST_VERSION:
            from .rules import exile_count_reveal

            if exile_count_reveal.IMMEDIATE_FIELD in intent.original_effect:
                return exile_count_reveal.resume_exile_order(
                    host, item, intent.original_effect, instruction_pointer=frame["instruction_pointer"],
                )
            from .rules.laezels_acrobatics import commit_composed_exile_order

            return commit_composed_exile_order(host, item, intent.original_effect, frame["instruction_pointer"])
        plan=default_semantic_interpreter().lower_for_seats(intent.original_effect,actor=item.controller,
            default_reason=item.label,seats=host.seats,active_seats=host.active_seats,apnap_order=host.apnap_order(),
            source=semantic_source_context(item,host.state.cards,instruction_pointer=frame['instruction_pointer']))
        if plan is None:return host.apply_effect(dict(intent.original_effect),actor=item.controller,as_cost=False)
        from .semantic_runtime.triggered_token_movement import seal_triggered_token_move_intents

        return execute_intent_plan(host, replace(plan, intents=seal_triggered_token_move_intents(host, item, plan.intents)))
