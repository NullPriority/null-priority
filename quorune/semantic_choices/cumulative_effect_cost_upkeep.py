from __future__ import annotations

"""Collect per-age benefits before one all-or-none upkeep payment."""
from typing import Any, Mapping

from ..cumulative_effect_cost_upkeep import UpkeepEffectCostSpec
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import PlaceCountersIntent,AddManaIntent
from ..semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent
from .context import ChoiceObjectView, SemanticChoiceContext
from .source_maintenance import _declined_source_sacrifice, _original_battlefield_source
from .model import AutoContinue,ScalarChoice,SemanticChoiceCompletion,SemanticChoiceError,SemanticChoicePreparation,SemanticChoiceRequest

_PHASE={'stage','effect_cost_age','effect_cost_recipients'}
_PRIVATE={'_choice_actor','_stack_label','_source_logical_object_id'}
_TRANSPORT={'action','action_id','a','cap','reason','plan','next','choice_schema'}


def resolved_age_count(source: ChoiceObjectView) -> int:
    """Read committed counters once per resolution, after replacement (CR 702.24b)."""
    age = source.counters.get("age", 0)
    if type(age) is not int or age < 0:
        raise SemanticChoiceError("Cumulative upkeep age counters are malformed")
    return age


def resolved_mana_price(
    source: ChoiceObjectView, per_counter: Mapping[str, int],
) -> tuple[dict[str, int], int]:
    """Use the same whole cost for the affordability snapshot and the offer."""
    age = resolved_age_count(source)
    return {key: amount * age for key, amount in per_counter.items()}, age


def upkeep_source(
    effect: Mapping[str, Any], context: SemanticChoiceContext,
) -> ChoiceObjectView | None:
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Cumulative upkeep payer changed")
    identity = context.source_logical_object_id
    if type(identity) is not str or not identity:
        raise SemanticChoiceError("Cumulative upkeep lost source incarnation")
    source = context.query.object(context.source_ref, zones=("battlefield",)) if context.source_ref else None
    if source is None or source.phased_out or source.logical_object_id != identity:
        if effect["source"] is not None:
            raise SemanticChoiceError("Cumulative upkeep source binding changed")
        return None
    if effect["source"] != source.ref:
        raise SemanticChoiceError("Cumulative upkeep source reference changed")
    return source


def place_upkeep_age(
    effect: Mapping[str, Any], context: SemanticChoiceContext, *,
    reason: str, placer: str | None = None,
    price_effect: Mapping[str, Any] | None = None,
) -> SemanticChoicePreparation:
    """Schedule pricing only after the counter owner finishes replacement."""
    ref = effect["source"]
    if type(ref) is not str or not ref or ref != context.source_ref:
        raise SemanticChoiceError("Cumulative upkeep age placement lost its source")
    if price_effect is None:
        price_effect = {**effect, "stage": "pay"}
    return SemanticChoicePreparation(
        request=None, continuation_effect=FrozenMap(effect),
        preparation_intents=(PlaceCountersIntent(
            actor=context.actor if placer is None else placer,
            object_refs=(ref,), counter_name="age",
            amount=1, reason=context.stack_label, source_ref=context.source_ref,
        ),),
        auto_continue=AutoContinue(
            reason, prepend_effects=(FrozenMap(price_effect),),
        ),
    )


def _spec(effect,actor):
    raw={k:v for k,v in effect.items() if k not in _PHASE|_PRIVATE}
    try:spec=UpkeepEffectCostSpec.from_effect(raw,actor=actor,source=effect.get('source'))
    except (TypeError,ValueError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
    stage = effect.get('stage')
    fields = set(effect) & _PHASE
    if (stage not in (None, 'pay', 'choose') or stage is None and fields
            or stage == 'pay' and fields != {'stage'}
            or stage == 'choose' and fields != _PHASE):
        raise SemanticChoiceError('Beneficial upkeep cost phase is malformed')
    return spec,raw


def _chosen(spec,effect):
    age = effect['effect_cost_age']
    try:
        spec.total(age)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    recipients = effect['effect_cost_recipients']
    if (not isinstance(recipients, (tuple, list))
            or recipients and (len(recipients) >= age or spec.kind != 'opponent_life_gain')
            or any(type(p) is not str or not p for p in recipients)):
        raise SemanticChoiceError('Beneficial upkeep cost declarations are malformed')
    return age,tuple(recipients)


def _eligible_opponents(spec, query, actor):
    return tuple(
        p for p in query.active_seats
        if spec.recipient_allowed(p, actor=actor, active_seats=query.active_seats)
        and query.life_gain_allowed(p)
    )


def prepare_cumulative_effect_cost_upkeep(effect,context):
    if set(effect)&_PRIVATE:raise SemanticChoiceError('Beneficial upkeep preparation contains completion-only fields')
    # Only the in-memory handoff between declarations needs this pair.
    # Persisted choices already carry the semantic frame and source incarnation.
    if effect.get("stage") == "choose":
        if (effect.get("upkeep_stack") != context.stack_ref
                or effect.get("upkeep_identity") != context.source_logical_object_id):
            raise SemanticChoiceError("Cumulative upkeep declaration changed triggers")
        effect = {k: v for k, v in effect.items() if k not in {"upkeep_stack", "upkeep_identity"}}
    spec, raw = _spec(effect, context.actor)
    source = upkeep_source(effect, context)
    if source is None:return SemanticChoicePreparation(request=None,continuation_effect=FrozenMap(effect),auto_continue=AutoContinue('Original upkeep permanent left battlefield'))
    if 'stage' not in effect:
        return place_upkeep_age(effect, context, reason='Commit age placement before pricing')
    if effect['stage'] == 'pay':
        age, recipients = resolved_age_count(source), ()
    else:
        age, recipients = _chosen(spec, effect)
        if not recipients:
            raise SemanticChoiceError("Cumulative upkeep repeat requires a prior declaration")
    opponents = _eligible_opponents(spec, context.query, context.actor) if spec.kind == 'opponent_life_gain' else ()
    if any(p not in opponents for p in recipients):
        opponents = ()
    if spec.kind == 'add_mana' or age == 0:
        choice = ScalarChoice(field_name='pay', legal_values=(True, False))
    else:
        choice = ScalarChoice(field_name='choice', legal_values=(*opponents, 'decline'))
    stored = {
        **raw, 'stage': 'choose', 'effect_cost_age': age,
        'effect_cost_recipients': list(recipients), '_choice_actor': context.actor,
        '_stack_label': context.stack_label,
        '_source_logical_object_id': context.source_logical_object_id,
    }
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt='Pay the complete upkeep cost or sacrifice the permanent.',
            choice=choice,
            public_context=FrozenMap({
                'payment_kind': spec.kind, 'age_counters': age,
                'chosen_costs': len(recipients), 'unit_amount': spec.unit_amount,
                'mana_color': spec.color, 'eligible_opponents': opponents,
            }),
        ),
        continuation_effect=FrozenMap(stored),
    )


def _validate_completion(continuation,query):
    effect=continuation.effect
    if set(effect)&_PRIVATE!=_PRIVATE:raise SemanticChoiceError('Beneficial upkeep completion identity is incomplete')
    actor = effect['_choice_actor']
    spec, raw = _spec(effect, actor)
    frame = continuation.semantic_frame
    if (effect.get('stage') != 'choose' or actor != frame.controller
            or continuation.stack_ref != frame.stack_object or actor not in query.active_seats
            or any(type(effect[k]) is not str or not effect[k] for k in _PRIVATE)):
        raise SemanticChoiceError('Beneficial upkeep completion identity changed')
    source = _original_battlefield_source(effect, query)
    if source is None or source.ref != effect['source']:
        raise SemanticChoiceError("Cumulative upkeep source changed during payment")
    age, recipients = _chosen(spec, effect)
    return effect,spec,raw,actor,age,recipients


def complete_cumulative_effect_cost_upkeep(continuation,response,query):
    effect,spec,raw,actor,age,recipients=_validate_completion(continuation,query)
    if spec.kind=='add_mana' or age==0:
        if set(response)-(_TRANSPORT|{'pay'}) or type(response.get('pay'))is not bool:raise SemanticChoiceError('Beneficial upkeep requires pay or decline')
        if not response['pay']:return _declined_source_sacrifice(effect,query)
        return SemanticChoiceCompletion(intents=tuple(AddManaIntent(player=actor,color=spec.color,amount=spec.unit_amount,actor=actor,reason=effect['_stack_label'],source_ref=effect['source']) for _ in range(age)))
    if set(response)-(_TRANSPORT|{'choice'}) or type(response.get('choice'))is not str:raise SemanticChoiceError('Choose an eligible opponent or decline')
    player=response['choice']
    if player=='decline':return _declined_source_sacrifice(effect,query)
    eligible = _eligible_opponents(spec, query, actor)
    selected = (*recipients, player)
    if any(p not in eligible for p in selected):
        raise SemanticChoiceError('Beneficial upkeep selected an inactive, own or prohibited opponent')
    if len(selected) < age:
        return SemanticChoiceCompletion(repeat_effect=FrozenMap({
            **raw, 'stage': 'choose', 'effect_cost_age': age,
            'effect_cost_recipients': list(selected),
            'upkeep_stack': continuation.stack_ref,
            'upkeep_identity': effect['_source_logical_object_id'],
        }))
    return SemanticChoiceCompletion(intents=(LifeGainCostBatchIntent(actor=actor,players=selected,amount=spec.unit_amount,reason=effect['_stack_label'],source_ref=effect['source']),))
