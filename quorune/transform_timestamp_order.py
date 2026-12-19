from __future__ import annotations

"""Authenticated timestamp ordering through the existing decision lifecycle."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace

from .errors import GameRuleError
from .replacement.immutable import FrozenMap
from .semantic_choices.model import OrderingChoice, ScalarChoice
from .transform_order_model import TransformTimestampContinuation,TransformTimestampRequest,TransformTimestampOrderRequired

_SELECTED=ContextVar('selected_transform_timestamp_order',default=None)
_CONTEXT_FIELDS=('active_player','turn_sequence','phase_index','phase','step')


def select_transform_timestamp_cards(host,cards,*,reason,day_night_instruction,expected_counts,opponent_choices=()):
    # Verify the same APNAP invariant before issuing a choice and on resume.
    from .transform_timestamp_model import ordered_transform_cards
    cards = tuple(cards)
    if len({card.object_id for card in cards}) != len(cards):
        raise GameRuleError("Duplicate transform timestamp subject")
    if len(cards) > 1 and cards != ordered_transform_cards(cards, host.apnap_order()):
        raise GameRuleError("Transform timestamp APNAP order changed")
    request=TransformTimestampRequest(tuple(FrozenMap(card.to_dict()) for card in cards),reason,
        day_night_instruction,FrozenMap({card.object_id:expected_counts[card.object_id]
            for card in cards if card.object_id in expected_counts}), tuple(opponent_choices))
    selected=_SELECTED.get()
    if selected is not None and not selected[2]:
        saved,ids,_used,opponents=selected
        if saved!=request:raise GameRuleError('Transform timestamp batch changed before resumption')
        _SELECTED.set((saved,ids,True,opponents))
        by_id={card.object_id:card for card in cards}
        return tuple(by_id[object_id] for object_id in ids)
    if request.choices or request.opponent_choices:raise TransformTimestampOrderRequired(request)
    return tuple(cards)


def selected_transform_opponents(choices):
    if not choices:
        return {}
    selected = _SELECTED.get()
    if selected is None or not selected[2] or tuple(choices) != selected[0].opponent_choices:
        raise GameRuleError("The transform batch has no committed opponent choices")
    return {choice.identity.object_id: (choice, seat)
            for choice, seat in zip(choices, selected[3], strict=True)}


def _schema(refs):
    return OrderingChoice(field_name='cards',legal_refs=refs,visibility='actor_private',
        schema_extras=FrozenMap({'type':'object_ref_array','shape':'ref_array','order':'earliest_first'})).choice_schema()


def _choice_payload(frame):
    choice=frame.current_choice
    if choice is None:raise GameRuleError('Transform timestamp order is already complete')
    actor,refs=choice
    names={value['ref']:value['printed_name'] for value in frame.request.subjects}
    return {'prompt':'Order your permanents by timestamp, earliest first.',
        'cards':[{'id':ref,'name':names[ref]} for ref in refs],
        'previous_orders':[{'controller':prior_actor,'cards':list(order)}
            for (prior_actor,_refs),order in zip(frame.request.choices,frame.orders)],
        'legal_actions':[{'id':'order','action':'order','label':'Confirm timestamp order','choice_schema':_schema(refs)}],
        **({'previous_opponents': _previous_opponents(frame)} if frame.opponents else {})}


def _previous_opponents(frame):
    return [{'card': choice.reference, 'opponent': opponent}
            for choice, opponent in zip(frame.request.opponent_choices, frame.opponents)]


def _issue(host,frame):
    # Recheck the retained order before exposing any controller's choice.
    frame.request.validate_current(host)
    if frame.resume_kind == "resolution":
        # Validate before every new principal receives a prompt, including
        # intermediate APNAP handoffs after a restored decision.
        _resolution_item(host, frame.resolution, designation=bool(frame.request.opponent_choices))
    opponent = frame.current_opponent_choice
    if opponent is not None:
        actor = opponent.controller
        if actor not in host.active_seats:
            raise GameRuleError('Transform designation controller is not a participant')
        payload = _opponent_payload(frame)
        host.permissions.issue(kind='permanent.transform_opponent', role='pilot', actors=[actor],
            allowed_actions=['choose'], payload_by_actor={actor: payload},
            continuation={'transform_timestamp_order': frame.to_dict()})
        return
    choice=frame.current_choice
    if choice is None:raise GameRuleError('Transform timestamp order is already complete')
    actor,_refs=choice
    if actor not in host.active_seats:raise GameRuleError('Transform timestamp controller is not a participant')
    host.permissions.issue(kind='permanent.timestamp_order',role='pilot',actors=[actor],allowed_actions=['order'],
        payload_by_actor={actor:_choice_payload(frame)},
        continuation={'transform_timestamp_order':frame.to_dict()})


def _opponent_payload(frame):
    choice = frame.current_opponent_choice
    if choice is None:
        raise GameRuleError('Transform opponent designation is already complete')
    schema = ScalarChoice('choice', legal_values=choice.opponents).choice_schema()
    return {'prompt': f'Choose an opponent as this permanent transforms into {choice.next_face}.',
            'card': choice.reference, 'options': [{'id': seat, 'label': seat} for seat in choice.opponents],
            'previous_opponents': _previous_opponents(frame),
            'legal_actions': [{'id': 'choose', 'action': 'choose', 'label': 'Choose an opponent',
                               'choice_schema': schema}]}


def begin_transform_timestamp_order(host,request,*,resume_kind,held_triggers=()):
    frame=TransformTimestampContinuation(request,FrozenMap({key:getattr(host.state,key) for key in _CONTEXT_FIELDS}),
        resume_kind,host.state.priority_player,tuple(FrozenMap(item.to_dict()) for item in held_triggers))
    _issue(host,frame)


def _validate_context(host,frame):
    if frame.context!=FrozenMap({key:getattr(host.state,key) for key in _CONTEXT_FIELDS}):
        raise GameRuleError('Transform timestamp turn or step changed')
    if (frame.priority_player is not None and frame.priority_player not in host.state.players
            or frame.context['active_player'] is not None and frame.context['active_player'] not in host.state.players):
        raise GameRuleError('Transform timestamp continuation names an unknown player')


@contextmanager
def _selected_order(frame):
    token=_SELECTED.set((frame.request,frame.ordered_ids,False,frame.opponents))
    try:
        yield
        if not _SELECTED.get()[2]:raise GameRuleError('Transform timestamp instruction did not resume')
    finally:_SELECTED.reset(token)


def _validate_delayed_face_parent(host, item, retained):
    """A single dynamic instruction must still match its consumed delayed trigger."""
    from .delayed_object_model import OBJECT_TIMINGS, validate_delayed_object_instruction

    effect = retained["effect"]
    original = {key: value for key, value in effect.items() if key != "reason"}
    try:
        validate_delayed_object_instruction(original)
    except (TypeError, KeyError, ValueError) as exc:
        raise GameRuleError("Malformed delayed face instruction") from exc
    source = host.state.cards.get(item.source_object_id)
    obj = original["object"]
    if (source is None or not obj or source.zone != "battlefield" or source.phased_out
            or source.ref != obj["reference"] or source.logical_object_id != obj["logical_object_id"]
            or original["expected_transform_count"] is None
            or source.transform_count != original["expected_transform_count"]):
        raise GameRuleError("Delayed face source changed while choosing an opponent")
    trigger_ref = item.context.get("delayed_trigger_ref")
    matches = [row for row in host.state.delayed_triggers if row.ref == trigger_ref]
    if type(trigger_ref) is not str or not trigger_ref or len(matches) != 1:
        raise GameRuleError("Missing original delayed face trigger")
    trigger, = matches
    expected = (FrozenMap(original),)
    if (not host.state.stack or host.state.stack[-1] is not item
            or item.kind != "triggered_ability" or item.semantic_key
            or trigger.active is not False or trigger.once is not True
            or item.context.get("event") != "step.begin"
            or trigger.event_kind != "step.begin" or trigger.condition != OBJECT_TIMINGS["end_of_combat"]
            or trigger.controller != item.controller or trigger.source_object_id != item.source_object_id
            or trigger.source_logical_object_id != item.context.get("source_logical_object_id")
            or obj["logical_object_id"] != trigger.source_logical_object_id
            or retained["remaining"] or retained["destination"] != item.default_destination
            or retained["note"] != item.notes or retained["semantic_frame"]["instruction_pointer"] != 0
            or tuple(item.context.get("dynamic_effects", ())) != expected
            or tuple(trigger.stack_template.get("context", {}).get("dynamic_effects", ())) != expected):
        raise GameRuleError("Delayed face instruction changed while choosing an opponent")


def _resolution_item(host, retained, *, designation=False):
    from .semantic_choices.model import SemanticChoiceFrame
    from .card_overrides import normalize_game_record_v3_effect
    from .rules.subtype_transform import SubtypeTransformSpec
    from .delayed_object_model import DELAYED_FACE_ACTIONS, RESOLVE_OBJECT_ACTION

    effect = retained["effect"]
    delayed = (designation and effect.get("op") == RESOLVE_OBJECT_ACTION
               and effect.get("schema_version") in DELAYED_FACE_ACTIONS)
    if not delayed:
        if not designation or effect.get("card") is None:
            SubtypeTransformSpec.from_effect(effect)
        elif effect.get("op") != "transform":
            raise GameRuleError("The designation parent is not a transform instruction")
    semantic = SemanticChoiceFrame.from_dict(retained['semantic_frame'])
    matches = [item for item in host.state.stack if item.ref == retained['stack_ref']]
    if len(matches) != 1 or matches[0] is not host.state.stack[-1]:
        raise GameRuleError('Transform ordering requires one current top stack object')
    item, = matches
    if item.controller!=semantic.controller:
        raise GameRuleError('Transform ordering resolving stack object changed')
    host._validate_semantic_frame(semantic.to_dict(),item)
    if delayed:
        _validate_delayed_face_parent(host, item, retained)
        return item, semantic
    program=host.semantics.get(item.semantic_key)
    pointer=semantic.instruction_pointer
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not 0<=pointer<len(program.effects)):
        raise GameRuleError('Transform ordering requires its current trusted parent instruction')
    expected=normalize_game_record_v3_effect(host._semantic_value(program.effects[pointer],item))
    if FrozenMap(expected)!=FrozenMap(retained['effect']):
        raise GameRuleError('Transform ordering parent effect differs from its trusted instruction')
    return item,semantic


def issue_transform_resolution_order(host,item,required,effect,remaining,destination,note,instruction_pointer):
    semantic_frame = host._semantic_frame(item, instruction_pointer=instruction_pointer)
    if semantic_frame["semantic_program_id"] is None:
        semantic_frame = {**semantic_frame, "semantic_program_id": ""}
    retained=FrozenMap({'stack_ref':item.ref,'effect':dict(effect),'remaining':list(remaining),
        'destination':destination,'note':note, 'semantic_frame':semantic_frame})
    frame=TransformTimestampContinuation(required.request,
        FrozenMap({key:getattr(host.state,key) for key in _CONTEXT_FIELDS}),
        'resolution',host.state.priority_player,(),resolution=retained)
    _issue(host,frame)


def _resume(host,frame,*,selected):
    from .model import StackItem
    from .replacement.immutable import thaw_value
    _validate_context(host,frame)
    triggers=[StackItem.from_dict(thaw_value(value)) for value in frame.held_triggers
        if value['controller'] in host.active_seats]
    def run():
        if frame.resume_kind=='untap':
            from .untap_step_coordination import coordinate_untap_step
            coordinate_untap_step(host,phase=frame.context['phase'],step=frame.context['step'],
                active_player=frame.context['active_player'],held_triggers=triggers,phasing_complete=True)
        elif frame.resume_kind=='resolution':
            from .replacement.immutable import thaw_value
            retained=frame.resolution
            if not selected and not any(item.ref==retained['stack_ref'] for item in host.state.stack):
                if not host._stabilize():host._grant_priority(host.state.active_player)
                return
            item,semantic=_resolution_item(host,retained,designation=bool(frame.request.opponent_choices))
            host._continue_resolution(stack_ref=item.ref,
                effects=[thaw_value(retained['effect']),*(thaw_value(e) for e in retained['remaining'])],
                destination=retained['destination'],note=retained['note'],
                instruction_pointer=semantic.instruction_pointer)
        elif not host._stabilize():
            host._grant_priority(frame.priority_player or host.state.active_player)
    if selected:
        with _selected_order(frame):run()
    else:run()


def complete_transform_timestamp_order(host,decision):
    if set(decision.continuation)!={'transform_timestamp_order'}:
        raise GameRuleError('Transform timestamp continuation is malformed')
    frame=TransformTimestampContinuation.from_dict(decision.continuation['transform_timestamp_order'])
    _validate_context(host,frame);frame.request.validate_current(host)
    if frame.current_opponent_choice is not None:
        _complete_transform_opponent(host, decision, frame)
        return
    choice=frame.current_choice
    if choice is None:raise GameRuleError('Transform timestamp choice is already complete')
    actor,refs=choice
    if (decision.kind!='permanent.timestamp_order' or decision.role!='pilot' or decision.actors!=[actor]
            or actor not in host.active_seats or set(decision.responses)!={actor}):
        raise GameRuleError('Transform timestamp ordering principal changed')
    if FrozenMap(decision.payload_by_actor)!=FrozenMap({actor:_choice_payload(frame)}):
        raise GameRuleError('Transform timestamp issued payload changed')
    response=decision.responses[actor]
    if set(response)-{'action','cards','choice_schema','label'} or response.get('action')!='order':
        raise GameRuleError('Transform timestamp response has unsupported fields')
    if 'label' in response and response['label']!='Confirm timestamp order':
        raise GameRuleError('Transform timestamp delivered label changed')
    if 'choice_schema' in response and FrozenMap(response['choice_schema'])!=FrozenMap(_schema(refs)):
        raise GameRuleError('Transform timestamp delivered schema changed')
    updated=frame.with_order(response.get('cards'))
    if updated.current_choice is not None or updated.current_opponent_choice is not None:_issue(host,updated)
    else:_resume(host,updated,selected=True)


def _complete_transform_opponent(host, decision, frame):
    actor = frame.current_opponent_choice.controller
    if (decision.kind != 'permanent.transform_opponent' or decision.role != 'pilot'
            or decision.actors != [actor] or actor not in host.active_seats or set(decision.responses) != {actor}):
        raise GameRuleError('Transform opponent choice principal changed')
    payload = _opponent_payload(frame)
    if FrozenMap(decision.payload_by_actor) != FrozenMap({actor: payload}):
        raise GameRuleError('Transform opponent choice payload changed')
    response = decision.responses[actor]
    legal, = payload['legal_actions']
    if (set(response) - {'action', 'choice', 'choice_schema', 'label'} or response.get('action') != 'choose'
            or 'label' in response and response['label'] != legal['label']
            or 'choice_schema' in response and FrozenMap(response['choice_schema']) != FrozenMap(legal['choice_schema'])):
        raise GameRuleError('Transform opponent response has unsupported fields')
    updated = frame.with_opponent(response.get('choice'))
    if updated.current_choice is not None or updated.current_opponent_choice is not None:
        _issue(host, updated)
    else:
        _resume(host, updated, selected=True)


def reconcile_transform_timestamp_order_after_departure(host):
    decision=host.state.pending_decision
    if decision is None or decision.kind not in {'permanent.timestamp_order', 'permanent.transform_opponent'}:return
    frame=TransformTimestampContinuation.from_dict(decision.continuation.get('transform_timestamp_order'))
    host.permissions.invalidate_current()
    if not host.state.game_over:_resume(host,replace(frame,orders=(),opponents=()),selected=False)
