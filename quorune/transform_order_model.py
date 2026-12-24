from __future__ import annotations

"""Closed retained data for a simultaneous transform timestamp choice."""

from collections.abc import Mapping
from dataclasses import dataclass,replace

from .replacement.immutable import FrozenMap,thaw_value
from .rules.transform_opponent_designation import TransformOpponentSubject


class TransformTimestampModelError(ValueError):
    """A saved transform-order value violates its closed domain schema."""


@dataclass(frozen=True,slots=True)
class TransformTimestampRequest:
    subjects: tuple[FrozenMap,...]
    reason: str
    day_night_instruction: bool
    expected_counts: FrozenMap
    opponent_choices: tuple[TransformOpponentSubject, ...] = ()

    def __post_init__(self):
        from .model import CardInstance
        if (not isinstance(self.subjects,(list,tuple)) or type(self.reason) is not str or not self.reason
                or type(self.day_night_instruction) is not bool or not isinstance(self.expected_counts,Mapping)):
            raise TransformTimestampModelError('Transform timestamp request is malformed')
        try:
            subjects=tuple(FrozenMap(value) for value in self.subjects)
            cards=tuple(CardInstance.from_dict(thaw_value(value)) for value in subjects)
        except (TypeError,ValueError,KeyError) as error:raise TransformTimestampModelError('Transform timestamp subject data is malformed') from error
        if (any(
                card.zone!='battlefield'
                or card.face_down
                or card.phased_out
                or type(card.controller) is not str
                or not card.controller
                or type(card.transform_count) is not int
                or card.transform_count<0
                or FrozenMap(card.to_dict())!=raw
                for card,raw in zip(cards,subjects))
                or len({card.object_id for card in cards})!=len(cards)
                or len({card.ref for card in cards})!=len(cards)):
            raise TransformTimestampModelError('Transform timestamp subjects must be canonical current permanents')
        controllers=[card.controller for card in cards]
        seen=[]
        for actor in controllers:
            if not seen or seen[-1]!=actor:
                if actor in seen:raise TransformTimestampModelError('Transform timestamp controller groups must be contiguous')
                seen.append(actor)
        counts=FrozenMap(self.expected_counts)
        if self.day_night_instruction:
            if counts:
                raise TransformTimestampModelError('Day/night transform instructions cannot bind count snapshots')
        elif (set(counts)!={card.object_id for card in cards}
                or any(type(value) is not int or value<0 for value in counts.values())
                or any(counts[card.object_id]!=card.transform_count for card in cards)):
            raise TransformTimestampModelError('Transform timestamp count snapshots are malformed')
        object.__setattr__(self,'subjects',subjects);object.__setattr__(self,'expected_counts',counts)
        choices = tuple(self.opponent_choices)
        if (any(not isinstance(choice, TransformOpponentSubject) for choice in choices)
                or len({choice.identity for choice in choices}) != len(choices)):
            raise TransformTimestampModelError('Transform opponent subjects must be exact distinct incarnations')
        object.__setattr__(self, 'opponent_choices', choices)

    @property
    def groups(self):
        actors=tuple(dict.fromkeys(value['controller'] for value in self.subjects))
        return tuple((actor,tuple(value['ref'] for value in self.subjects if value['controller']==actor)) for actor in actors)

    @property
    def choices(self):return tuple((actor,refs) for actor,refs in self.groups if len(refs)>1)

    def validate_current(self,host):
        from .transform_timestamp_model import ordered_transform_cards
        cards=[]
        for raw in self.subjects:
            card=host.state.cards.get(raw['object_id'])
            if card is None or FrozenMap(card.to_dict())!=raw:
                raise TransformTimestampModelError('Transform timestamp subject changed while ordering')
            cards.append(card)
        if tuple(cards)!=ordered_transform_cards(cards,host.apnap_order()):
            raise TransformTimestampModelError('Transform timestamp APNAP order changed')
        if self.opponent_choices:
            from .permanent_transform import _prepared_transform_faces
            from .rules.transform_opponent_designation import opponent_subject

            for choice in self.opponent_choices:
                card = host.state.cards.get(choice.identity.object_id)
                if card is None:
                    raise TransformTimestampModelError('The transforming choice subject left')
                faces = _prepared_transform_faces(host, card, expected_transform_count=choice.transform_count,
                                                  day_night_instruction=self.day_night_instruction)
                if opponent_subject(host, card, faces) != choice:
                    raise TransformTimestampModelError('The transforming source, controller, or eligible opponents changed')

    def to_dict(self):
        result = {'subjects':[thaw_value(value) for value in self.subjects],'reason':self.reason,
            'day_night_instruction':self.day_night_instruction,'expected_counts':thaw_value(self.expected_counts)}
        if self.opponent_choices:
            result['opponent_choices'] = [choice.to_dict() for choice in self.opponent_choices]
        return result

    @classmethod
    def from_dict(cls,value):
        fields = {'subjects','reason','day_night_instruction','expected_counts'}
        if (not isinstance(value,Mapping) or set(value) not in (fields, fields | {'opponent_choices'})
                or not isinstance(value['subjects'],list) or any(not isinstance(item,Mapping) for item in value['subjects'])):
            raise TransformTimestampModelError('Transform timestamp request has a closed schema')
        choices = value.get('opponent_choices', ())
        if 'opponent_choices' in value and (not isinstance(choices, list) or not choices):
            raise TransformTimestampModelError('Saved transform opponent choices are nonempty')
        return cls(tuple(value['subjects']),value['reason'],value['day_night_instruction'],value['expected_counts'],
                   tuple(TransformOpponentSubject.from_dict(choice) for choice in choices))


class TransformTimestampOrderRequired(Exception):
    def __init__(self,request):
        self.request=request
        super().__init__('Controller timestamp order is required')


@dataclass(frozen=True,slots=True)
class TransformTimestampContinuation:
    request: TransformTimestampRequest
    context: FrozenMap
    resume_kind: str
    priority_player: str | None
    held_triggers: tuple[FrozenMap,...]
    orders: tuple[tuple[str,...],...]=()
    resolution: FrozenMap | None = None
    opponents: tuple[str, ...] = ()

    def __post_init__(self):
        from .model import StackItem
        if (not isinstance(self.request,TransformTimestampRequest) or not isinstance(self.context,Mapping)
                or self.resume_kind not in {'untap','stabilize','resolution'}
                or self.priority_player is not None and type(self.priority_player) is not str):
            raise TransformTimestampModelError('Transform timestamp continuation is malformed')
        context=FrozenMap(self.context)
        if (set(context)!={'active_player','turn_sequence','phase_index','phase','step'}
                or any(type(context[key]) is not int or context[key]<0 for key in ('turn_sequence','phase_index'))
                or any(type(context[key]) is not str or not context[key] for key in ('phase','step'))
                or context['active_player'] is not None and type(context['active_player']) is not str
                or self.resume_kind=='untap' and (context['phase']!='beginning' or context['step']!='untap' or context['phase_index']!=0)):
            raise TransformTimestampModelError('Transform timestamp turn context is malformed')
        if self.resume_kind == 'resolution':
            value = self.resolution
            if (not isinstance(value, Mapping)
                    or set(value) != {'stack_ref','effect','remaining','destination','note','semantic_frame'}
                    or type(value['stack_ref']) is not str or not value['stack_ref']
                    or not isinstance(value['effect'], Mapping)
                    or not isinstance(value['remaining'], (list,tuple))
                    or any(not isinstance(item,Mapping) for item in value['remaining'])
                    or type(value['note']) is not str
                    or value['destination'] is not None and type(value['destination']) is not str
                    or not isinstance(value['semantic_frame'],Mapping)
                    or value['semantic_frame'].get('stack_object') != value['stack_ref']
                    or type(value['semantic_frame'].get('instruction_pointer')) is not int
                    or value['semantic_frame']['instruction_pointer'] < 0
                    or self.held_triggers or self.request.day_night_instruction):
                raise TransformTimestampModelError('Transform resolution continuation is malformed')
            object.__setattr__(self,'resolution',FrozenMap(value))
        elif self.resolution is not None:
            raise TransformTimestampModelError('Historical transform continuations cannot carry resolution data')
        triggers=tuple(FrozenMap(value) for value in self.held_triggers)
        trigger_ids=[];trigger_refs=[]
        for value in triggers:
            try:item=StackItem.from_dict(thaw_value(value))
            except (TypeError,ValueError,KeyError) as error:
                raise TransformTimestampModelError('Transform timestamp held trigger data is malformed') from error
            if item.kind!='triggered_ability' or FrozenMap(item.to_dict())!=value:
                raise TransformTimestampModelError('Transform timestamp held trigger is malformed')
            trigger_ids.append(item.stack_id);trigger_refs.append(item.ref)
        if len(trigger_ids)!=len(set(trigger_ids)) or len(trigger_refs)!=len(set(trigger_refs)):
            raise TransformTimestampModelError('Transform timestamp held triggers must be unique')
        orders=tuple(tuple(value) for value in self.orders)
        if len(orders)>len(self.request.choices):raise TransformTimestampModelError('Too many transform timestamp orders')
        for order,(_actor,refs) in zip(orders,self.request.choices):
            self.validate_order(order,refs)
        opponents = tuple(self.opponents)
        if (len(opponents) > len(self.request.opponent_choices)
                or orders and len(opponents) != len(self.request.opponent_choices)
                or any(type(seat) is not str or seat not in choice.opponents
                       for choice, seat in zip(self.request.opponent_choices, opponents))):
            raise TransformTimestampModelError('Saved transform opponent selections are invalid')
        object.__setattr__(self, 'opponents', opponents)
        object.__setattr__(self,'context',context);object.__setattr__(self,'held_triggers',triggers)
        object.__setattr__(self,'orders',orders)

    @staticmethod
    def validate_order(order,refs):
        if (not isinstance(order,(list,tuple)) or any(type(value) is not str for value in order)
                or len(order)!=len(set(order)) or len(order)!=len(refs) or set(order)!=set(refs)):
            raise TransformTimestampModelError('Order every transform timestamp subject exactly once')

    @property
    def current_choice(self):
        if self.current_opponent_choice is not None or len(self.orders) == len(self.request.choices):
            return None
        return self.request.choices[len(self.orders)]

    def with_order(self,order):
        choice=self.current_choice
        if choice is None:raise TransformTimestampModelError('Transform timestamp orders are already complete')
        self.validate_order(order,choice[1])
        return replace(self,orders=(*self.orders,tuple(order)))

    @property
    def current_opponent_choice(self):
        if len(self.opponents) == len(self.request.opponent_choices):
            return None
        return self.request.opponent_choices[len(self.opponents)]

    def with_opponent(self, seat):
        choice = self.current_opponent_choice
        if choice is None or type(seat) is not str or seat not in choice.opponents:
            raise TransformTimestampModelError('Choose a currently eligible opponent for this transformation')
        return replace(self, opponents=(*self.opponents, seat))

    @property
    def ordered_ids(self):
        if self.current_choice is not None or self.current_opponent_choice is not None:
            raise TransformTimestampModelError('Transform choices are incomplete')
        selected=dict(zip((actor for actor,_refs in self.request.choices),self.orders))
        by_ref={value['ref']:value['object_id'] for value in self.request.subjects}
        return tuple(by_ref[ref] for actor,refs in self.request.groups for ref in selected.get(actor,refs))

    def to_dict(self):
        version = 3 if self.request.opponent_choices else 2 if self.resolution is not None else 1
        result = {'schema_version':version,
            'request':self.request.to_dict(),'context':thaw_value(self.context),
            'resume_kind':self.resume_kind,'priority_player':self.priority_player,
            'held_triggers':[thaw_value(value) for value in self.held_triggers],
            'orders':[list(value) for value in self.orders]}
        if self.resolution is not None:result['resolution']=thaw_value(self.resolution)
        if self.request.opponent_choices:
            result['opponents'] = list(self.opponents)
        return result

    @classmethod
    def from_dict(cls,value):
        fields={'schema_version','request','context','resume_kind','priority_player','held_triggers','orders'}
        if (not isinstance(value,Mapping) or type(value.get('schema_version')) is not int
                or value['schema_version'] not in {1,2,3}):
            raise TransformTimestampModelError('Transform timestamp continuation has a closed schema')
        version = value['schema_version']
        expected = fields | ({'opponents'} if version == 3 else set())
        if version == 2 or version == 3 and value.get('resume_kind') == 'resolution':
            expected.add('resolution')
        if (set(value) != expected
                or any(not isinstance(value[key],list) for key in ('held_triggers','orders'))
                or any(not isinstance(order,list) for order in value['orders'])
                or any(not isinstance(item,Mapping) for item in value['held_triggers'])
                or value['schema_version']==1 and value['resume_kind']=='resolution'
                or version==2 and (value['resume_kind']!='resolution' or value['resolution'] is None)
                or version==3 and not isinstance(value['opponents'], list)):
            raise TransformTimestampModelError('Transform timestamp continuation has a closed schema')
        request = TransformTimestampRequest.from_dict(value['request'])
        if bool(request.opponent_choices) != (version == 3):
            raise TransformTimestampModelError('Transform opponent continuation has the wrong version')
        return cls(request,value['context'],value['resume_kind'],
            value['priority_player'],tuple(value['held_triggers']),tuple(tuple(order) for order in value['orders']),
            value.get('resolution'), tuple(value.get('opponents', ())))
