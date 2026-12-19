from __future__ import annotations

"""Single-object Connive and shared CR 701.44d / 701.50c subject selection."""

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Protocol, TypeVar

from ..connive import CONNIVE_CAPABILITY, CONNIVE_OPERATION, ConnivingObject, FixedConniveSpec
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.connive_intent import ConniveCompletedIntent
from ..semantic_runtime.intents import DrawCardsIntent, MoveObjectsSimultaneouslyIntent, PlaceCountersIntent
from ..zone_trigger_events import ZoneTransitionKind
from .context import SemanticChoiceContext, SemanticChoiceQuery, round_answer
from .model import (AutoContinue, ObjectChoice, SemanticChoiceCompletion,
                    SemanticChoiceContinuation, SemanticChoiceError,
                    SemanticChoicePreparation, SemanticChoiceRequest)


_BASE_FIELDS = {'op', 'card', 'player', 'spec', '_connive_stage', '_conniver'}
_ORDERED_BASE_FIELDS = ('op', 'card', 'player', 'spec', '_connive_stage', '_conniver')


class PermanentSubject(Protocol):
    """Original battlefield identity and its last observed controller."""

    @property
    def object_id(self) -> str: ...
    @property
    def logical_object_id(self) -> str: ...
    @property
    def ref(self) -> str: ...
    @property
    def controller(self) -> str: ...


_Subject = TypeVar("_Subject", bound=PermanentSubject)


def subject_groups(
    apnap: Iterable[str], subjects: Iterable[_Subject], lookup: Callable[[_Subject], Any],
) -> tuple[tuple[str, tuple[_Subject, ...]], ...]:
    """CR 701.44d / 701.50c. Rebuild eligibility before each individual action."""
    order = tuple(apnap)
    if (not order or any(type(seat) is not str or not seat for seat in order)
            or len(order) != len(set(order))):
        raise SemanticChoiceError("Invalid APNAP order for simultaneous keyword actions")
    groups: dict[str, list[_Subject]] = {seat: [] for seat in order}
    seen_ids, seen_refs, seen_incarnations = set(), set(), set()
    for original in subjects:
        if any(type(field) is not str or not field for field in (
            original.object_id, original.logical_object_id, original.ref, original.controller,
        )):
            raise SemanticChoiceError("Missing permanent identity or last controller")
        if (original.object_id in seen_ids or original.ref in seen_refs
                or original.logical_object_id in seen_incarnations):
            raise SemanticChoiceError("A permanent cannot occur twice in this batch")
        seen_ids.add(original.object_id)
        seen_refs.add(original.ref)
        seen_incarnations.add(original.logical_object_id)
        card = lookup(original)
        # A returned object has a different incarnation. Conflicting identity
        # for the same incarnation is corrupt input, never evidence of departure.
        current = (card is not None and card.zone == "battlefield"
                   and card.logical_object_id == original.logical_object_id)
        if current and (card.object_id != original.object_id or card.ref != original.ref):
            raise SemanticChoiceError("Inconsistent battlefield identity for this incarnation")
        # A phased-out permanent is treated as absent. Use its last
        # observed controller even if the query still returns its row.
        current = current and not getattr(card, "phased_out", False)
        controller = card.controller if current else original.controller
        if type(controller) is not str or not controller or (current and controller not in groups):
            raise SemanticChoiceError("A current permanent must have an APNAP controller")
        if controller in groups:
            groups[controller].append(original)
    return tuple((seat, tuple(rows)) for seat, rows in groups.items() if rows)


def next_subject(
    groups: tuple[tuple[str, tuple[_Subject, ...]], ...], actor: str, cards: object,
) -> _Subject:
    """Only one pick is legal, even if the player controls the entire batch."""
    if (not groups or actor != groups[0][0] or not isinstance(cards, (tuple, list))
            or len(cards) != 1 or type(cards[0]) is not str):
        raise SemanticChoiceError("The first eligible controller must choose one permanent")
    for subject in groups[0][1]:
        if subject.ref == cards[0]:
            return subject
    raise SemanticChoiceError("The selected permanent is no longer eligible")


def _phase(effect, stage, **facts):
    return FrozenMap({**{key: effect[key] for key in _ORDERED_BASE_FIELDS},
                      '_connive_stage': stage, **facts})


def _validate(effect, actor):
    try:
        spec = FixedConniveSpec.from_dict(effect['spec'])
        conniver = ConnivingObject.from_dict(effect['_conniver'])
        stage = effect['_connive_stage']
        extra = {'draw': set(), 'discard': set(), 'counter': {'_discards'},
                 'event': {'_nonlands'}, 'choose_discard': {'_hand', '_required', '_stack_label'}}
        if type(stage) is not str or stage not in extra or set(effect) != _BASE_FIELDS | extra[stage]:
            raise ValueError('Connive continuation has unknown or missing fields')
        if effect['op'] != CONNIVE_OPERATION or effect['card'] != conniver.ref or effect['player'] != actor or actor != conniver.controller:
            raise ValueError('Connive continuation recipient binding changed')
        return spec, conniver, stage
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _auto(effect, *, intents=(), next_effect=None, reason):
    return SemanticChoicePreparation(
        request=None, continuation_effect=FrozenMap(effect), preparation_intents=tuple(intents),
        auto_continue=AutoContinue(reason=reason, prepend_effects=(next_effect,) if next_effect is not None else ()),
    )


def _discard_snapshot(query, actor, count):
    from ..random_discard import DiscardChoicePlan
    from ..errors import GameRuleError

    rows = tuple(query.objects(zones=('hand',), owner=actor))
    if any(type(row.ref) is not str or not row.ref or getattr(row, "zone", "hand") != "hand"
           for row in rows):
        raise SemanticChoiceError("Connive requires current hand references")
    rows = tuple(sorted(rows, key=lambda row: row.ref))
    # Never collapse two distinct discard options into one counter fact.
    for field in ("object_id", "logical_object_id"):
        identities = tuple(getattr(row, field) for row in rows)
        if (any(type(value) is not str or not value for value in identities)
                or len(set(identities)) != len(identities)):
            raise SemanticChoiceError("Connive requires distinct hand identities")
    try:
        plan = DiscardChoicePlan.for_affected_rows(
            rows, affected=actor, count=count, instruction=CONNIVE_OPERATION)
    except GameRuleError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    hand = {row.ref: {'logical_object_id': row.logical_object_id, 'nonland': 'land' not in row.types} for row in rows}
    return rows, plan, hand


def _discard_choice(plan, actor, required):
    return ObjectChoice(field_name='cards', legal_refs=plan.options_for(actor), zones=('hand',),
                                minimum=required, maximum=required, visibility='actor_private', owner_relation='actor')


def _discard_preparation(effect, context, spec):
    rows, plan, hand = _discard_snapshot(context.query, context.actor, spec.count)
    required = min(spec.count, len(rows))
    if required == 0:
        return _auto(effect, next_effect=_phase(effect, 'event', _nonlands=0), reason='No hand cards can be discarded')
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=f'Discard {required} card(s) to connive.',
            choice=_discard_choice(plan, context.actor, required),
            public_context=FrozenMap({'stack': context.stack_ref, 'operation': CONNIVE_OPERATION,
                                      'cards': [{'ref': row.ref, 'name': row.printed_name} for row in rows]}),
        ),
        continuation_effect=_phase(effect, 'choose_discard', _hand=hand, _required=required, _stack_label=context.stack_label),
    )


def _counter_preparation(effect, context, conniver, spec):
    discards = effect['_discards']
    if not isinstance(discards, Mapping) or len(discards) > spec.count or any(
        type(key) is not str or not key or type(nonland) is not bool for key, nonland in discards.items()
    ):
        raise SemanticChoiceError('Connive discard result identities are malformed')
    committed = set(context.query.committed_discard_incarnations())
    defined = set(context.query.defined_discard_characteristic_incarnations())
    nonlands = sum(nonland for identity, nonland in discards.items() if identity in committed and identity in defined)
    row = context.query.object(conniver.ref, zones=('battlefield',))
    intents = ()
    if nonlands and row is not None and not row.phased_out and row.logical_object_id == conniver.logical_object_id:
        intents = (PlaceCountersIntent(actor=context.actor, object_refs=(row.ref,), counter_name='+1/+1',
                                       amount=nonlands, reason=context.stack_label, source_ref=conniver.ref),)
    return _auto(effect, intents=intents, next_effect=_phase(effect, 'event', _nonlands=nonlands),
                 reason='Committed Connive discards determine counter placement')


@dataclass(frozen=True, slots=True)
class FixedConniveChoiceHandler:
    operation: str = CONNIVE_OPERATION
    handler_id: str = 'choice.hand.fixed-connive.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('CR 701.50', 'CR 121', 'CR 701.9', 'CR 122')
    capability_dependencies: tuple[str, ...] = (CONNIVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ('card', 'player', 'spec', '_connive_stage', '_conniver',
                                           '_hand', '_required', '_stack_label', '_discards', '_nonlands')
    private_data: tuple[str, ...] = ('hand',)
    projected_fields: tuple[str, ...] = ('prompt', 'cards', 'legal_actions.choice_schema.legal_refs')
    mutation_path: tuple[str, ...] = ('typed draw continuation', 'MoveObjectsSimultaneouslyIntent',
                                    'PlaceCountersIntent', 'ConniveCompletedIntent')
    replay_fixture: str = 'fixed-connive'
    test_modules: tuple[str, ...] = ('tests.test_fixed_controller_effect_sequences',)

    def prepare(self, effect: Mapping[str, Any], context: SemanticChoiceContext):
        spec, conniver, stage = _validate(effect, context.actor)
        if spec.count == 0:
            return _auto(effect, reason='Connive zero creates no event')
        if stage == 'draw':
            return _auto(effect, intents=(DrawCardsIntent(player=context.actor, count=spec.count,
                                                          reason=context.stack_label, private=True),),
                         next_effect=_phase(effect, 'discard'), reason='Connive draws before selecting discards')
        if stage == 'discard':
            return _discard_preparation(effect, context, spec)
        if stage == 'counter':
            return _counter_preparation(effect, context, conniver, spec)
        if stage == 'event':
            return _auto(effect, intents=(ConniveCompletedIntent(context.actor, conniver, spec.count,
                                                                effect['_nonlands'], context.stack_label),),
                         reason='Connive publishes only after its process finishes')
        raise SemanticChoiceError('Connive preparation cannot repeat a submitted discard choice')

    def complete(self, continuation: SemanticChoiceContinuation, response: Mapping[str, Any], query: SemanticChoiceQuery):
        effect = continuation.effect
        spec, conniver, stage = _validate(effect, effect.get('player'))
        if (stage != 'choose_discard' or 'cards' not in response
                or set(response) - {'cards', 'id', 'action_id', 'action', 'choice_schema'}):
            raise SemanticChoiceError('Connive requires its exact discard response')
        from ..errors import GameRuleError

        actor = conniver.controller
        _, plan, hand = _discard_snapshot(query, actor, spec.count)
        if (not hand or type(effect['_required']) is not int
                or effect['_required'] != min(spec.count, len(hand))
                or effect['_hand'] != FrozenMap(hand)
                or any(type(row['nonland']) is not bool for row in effect['_hand'].values())):
            raise SemanticChoiceError('Connive discard identity is unavailable or changed')
        submitted = round_answer(response, _discard_choice(plan, actor, effect['_required']))
        if not isinstance(submitted, (tuple, list)):
            raise SemanticChoiceError('Expected ordered discard references')
        selected = tuple(submitted)
        try:
            plan.validate_answer(responder=actor, instruction=effect['op'], refs=selected)
        except GameRuleError as exc:
            raise SemanticChoiceError('Connive requires exactly the offered number of distinct cards') from exc
        discards = {hand[ref]['logical_object_id']: hand[ref]['nonland'] for ref in selected}
        return SemanticChoiceCompletion(
            intents=(MoveObjectsSimultaneouslyIntent(actor=conniver.controller, object_refs=selected, expected_zones=('hand',),
                      destination='graveyard', reason=effect['_stack_label'], transition_kind=ZoneTransitionKind.DISCARD, owned_only=True,
                      discard_effect_origin=getattr(query, "discard_effect_origin", None)),),
            prepend_effects=(_phase(effect, 'counter', _discards=discards),),
        )
