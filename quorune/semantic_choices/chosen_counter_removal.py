"""Prepare and commit a resolving controllerâ€™s public counter-removal choice."""
from collections.abc import Mapping
from dataclasses import dataclass
from ..chosen_counter_removal_model import (
    ChosenCounterRemovalSpec, RemoveCounterBatchIntent, CHOSEN_COUNTER_REMOVAL_OPERATION,
    CHOSEN_COUNTER_REMOVAL_CAPABILITY, CHOSEN_COUNTER_REMOVAL_FIELDS,
    CHOSEN_COUNTER_QUANTITIES_FIELDS, CHOSEN_COUNTER_QUANTITIES_VERSION,
)
from ..continuous_effect_model import ContinuousObjectIdentity
from ..counter_snapshot import permanent_counter_snapshot
from ..counter_removal import (
    AllCounterRemovalResult,
    CounterRemoval,
    CounterRemovalError,
    CounterRemovalResult,
    LoyaltyRemovalForImpulseIntent,
    commit_counter_removals,
    plan_counter_removals,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..rules.loyalty_spell_results import LOYALTY_IMPULSE_CANDIDATES_FIELD, LOYALTY_IMPULSE_CHOICE_FIELD, loyalty_impulse_choice
from ..semantic_runtime.intents import RemoveCountersIntent
from .model import (AutoContinue, DistributionChoice, ObjectChoice, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
                    SemanticChoicePreparation, SemanticChoiceRequest)

_LOCAL = frozenset({'_chooser', '_target_identity', '_offered_kinds'})
_RESPONSE = frozenset({'counter_kind', 'action', 'action_id', 'a', 'cap', 'reason', 'plan',
                       'next', 'choice_schema', 'label'})
_QUANTITY_LOCAL = frozenset({"_chooser", "_target_identity", "_offered_amounts"})
_QUANTITY_RESPONSE = (_RESPONSE - {"counter_kind"}) | {"counter_amounts"}


def _target(query, ref):
    row = query.object(ref, zones=('battlefield',)) if ref is not None else None
    if row is None or row.phased_out:return None
    if any(type(value) is not str or not value for value in (row.object_id, row.logical_object_id)):
        raise SemanticChoiceError('The counter recipient requires its current object incarnation')
    return row


def _counter_kinds(target):
    if target is None:return ()
    if any(type(name) is not str or not name or type(count) is not int or count < 0
           for name, count in target.counters.items()):
        raise SemanticChoiceError('Public counters require named nonnegative exact counts')
    return tuple(sorted(name for name, count in target.counters.items() if count > 0))


def _counter_amounts(target):
    try:
        return permanent_counter_snapshot(target.counters) if target is not None else FrozenMap()
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _prepare_quantities(effect, context, target):
    offered = _counter_amounts(target)
    if not offered:
        return SemanticChoicePreparation(
            request=None, continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue("The original permanent has no counters to remove"),
        )
    maximum = min(effect["maximum"], sum(offered.values()))
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose up to three counters to remove.",
            choice=DistributionChoice("counter_amounts", tuple(offered), maximum_total=maximum),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": CHOSEN_COUNTER_REMOVAL_OPERATION,
                "target": target.ref, "available_counter_amounts": offered,
            }),
        ),
        continuation_effect=FrozenMap({
            **effect, "_chooser": context.actor, "_offered_amounts": offered,
            "_target_identity": ContinuousObjectIdentity(target.object_id, target.logical_object_id).to_dict(),
        }),
    )


def _complete_quantities(continuation, response, query):
    effect = continuation.effect
    if set(effect) != CHOSEN_COUNTER_QUANTITIES_FIELDS | _QUANTITY_LOCAL or set(response) - _QUANTITY_RESPONSE:
        raise SemanticChoiceError("Chosen counter quantity fields changed")
    try:
        ref, source = ChosenCounterRemovalSpec.decode(
            {key: effect[key] for key in CHOSEN_COUNTER_QUANTITIES_FIELDS}, materialized=True,
        )
        identity = ContinuousObjectIdentity.from_dict(effect["_target_identity"])
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    actor = effect["_chooser"]
    stack = query.stack_object(continuation.stack_ref)
    if (stack is None or stack.controller != actor or actor != continuation.semantic_frame.controller
            or actor not in query.active_seats):
        raise SemanticChoiceError("The original controller chooses the counter quantities")
    target = _target(query, ref)
    offered = effect["_offered_amounts"]
    if (target is None or (target.object_id, target.logical_object_id) != (identity.object_id, identity.logical_object_id)
            or not isinstance(offered, FrozenMap) or not offered or offered != _counter_amounts(target)):
        raise SemanticChoiceError("The original counter recipient or its available counters changed")
    selection = response.get("counter_amounts")
    if (not isinstance(selection, Mapping)
            or any(kind not in offered or type(amount) is not int or not 0 <= amount <= offered[kind]
                   for kind, amount in selection.items())
            or sum(selection.values()) > effect["maximum"]):
        raise SemanticChoiceError("Choose up to three currently available counters")
    amounts = FrozenMap({kind: amount for kind, amount in sorted(selection.items()) if amount})
    return SemanticChoiceCompletion(
        intents=(RemoveCounterBatchIntent(actor, ref, identity, amounts, source),) if amounts else (),
    )


def commit_chosen_counter_batch(host, intent: RemoveCounterBatchIntent) -> AllCounterRemovalResult:
    card = host._resolve_object(intent.actor, intent.object_ref, zones={"battlefield"})
    if (card.phased_out or (card.object_id, card.logical_object_id)
            != (intent.target.object_id, intent.target.logical_object_id)):
        raise GameRuleError("The selected counter recipient changed incarnation")
    try:
        plan = plan_counter_removals(host, tuple(
            CounterRemoval(card.object_id, name, amount, expected_logical_object_id=card.logical_object_id)
            for name, amount in intent.amounts.items()
        ))
        transitions = commit_counter_removals(host, plan)
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    result = AllCounterRemovalResult(
        object_id=card.object_id,
        removed=tuple((entry.counter_name, -entry.applied_delta) for entry in transitions),
    )
    host._record_all_removed_counters(result, card, actor=intent.actor, source_ref=intent.source_ref)
    return result


@dataclass(frozen=True, slots=True)
class ChosenCounterRemovalHandler:
    operation: str = CHOSEN_COUNTER_REMOVAL_OPERATION
    handler_id: str = 'choice.public.chosen-counter-removal.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('CR 101.3', 'CR 122.1', 'CR 122.2', 'CR 608.2b', 'CR 608.2d', 'CR 609.3')
    capability_dependencies: tuple[str, ...] = (CHOSEN_COUNTER_REMOVAL_CAPABILITY, 'counter.removal.fixed_effect')
    continuation_fields: tuple[str, ...] = tuple(sorted(CHOSEN_COUNTER_QUANTITIES_FIELDS | _LOCAL | _QUANTITY_LOCAL))
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ('prompt', 'legal_actions.choice_schema.legal_values')
    mutation_path: tuple[str, ...] = ('RemoveCountersIntent', 'counter_removal.commit_counter_removal_effect')
    replay_fixture: str = 'chosen-counter-removal'
    test_modules: tuple[str, ...] = ('tests.test_chosen_counter_removal',)

    def prepare(self, effect, context):
        try:ref, _ = ChosenCounterRemovalSpec.decode(effect, materialized=True)
        except (TypeError, ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
        if context.actor != context.stack_controller:
            raise SemanticChoiceError('The resolving controller chooses the counter kind')
        target = _target(context.query, ref)
        if effect["schema_version"] == CHOSEN_COUNTER_QUANTITIES_VERSION:
            return _prepare_quantities(effect, context, target)
        kinds = _counter_kinds(target)
        local = FrozenMap({**dict(effect), '_chooser': context.actor, '_offered_kinds': kinds,
            '_target_identity': {'object_id': target.object_id, 'logical_object_id': target.logical_object_id}
            if target is not None else None})
        if not kinds:
            return SemanticChoicePreparation(request=None, continuation_effect=local,
                auto_continue=AutoContinue(reason='The original permanent has no counter to remove'))
        return SemanticChoicePreparation(continuation_effect=local,
            request=SemanticChoiceRequest(prompt='Choose a counter to remove.',
                choice=ScalarChoice(field_name='counter_kind', legal_values=kinds),
                public_context=FrozenMap({'stack': context.stack_ref, 'operation': self.operation, 'target': ref})))

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if effect.get("schema_version") == CHOSEN_COUNTER_QUANTITIES_VERSION:
            return _complete_quantities(continuation, response, query)
        if set(effect) != CHOSEN_COUNTER_REMOVAL_FIELDS | _LOCAL or set(response) - _RESPONSE:
            raise SemanticChoiceError('Chosen counter removal fields changed')
        try:ref, source = ChosenCounterRemovalSpec.decode(
            {key: effect[key] for key in CHOSEN_COUNTER_REMOVAL_FIELDS}, materialized=True)
        except (TypeError, ValueError) as exc:raise SemanticChoiceError(str(exc)) from exc
        actor = effect['_chooser']
        stack = query.stack_object(continuation.stack_ref)
        if (stack is None or stack.controller != actor or actor != continuation.semantic_frame.controller
                or actor not in query.active_seats):
            raise SemanticChoiceError('The original resolving controller must choose the counter')
        target = _target(query, ref)
        identity = effect['_target_identity']
        if (not isinstance(identity, Mapping) or set(identity) != {'object_id', 'logical_object_id'}
                or target is None or (target.object_id, target.logical_object_id)
                != (identity['object_id'], identity['logical_object_id'])):
            raise SemanticChoiceError('The counter recipient changed incarnation')
        offered = effect['_offered_kinds']
        if (not isinstance(offered, (tuple, list)) or not offered
                or any(type(kind) is not str or not kind for kind in offered)
                or tuple(offered) != tuple(sorted(set(offered)))):
            raise SemanticChoiceError('The counter choice lost its original offered kinds')
        chosen = response.get('counter_kind')
        if type(chosen) is not str or chosen not in offered or chosen not in _counter_kinds(target):
            raise SemanticChoiceError('Choose one currently present offered counter kind')
        return SemanticChoiceCompletion(intents=(RemoveCountersIntent(actor=actor, object_ref=ref,
            counter_name=chosen, amount=1, reason='Remove one chosen counter', source_ref=source),))


def _loyalty_removal_candidates(query, actor):
    return tuple(sorted((row for row in query.objects(zones=("battlefield",), controller=actor)
                         if not row.phased_out and row.counters.get("loyalty", 0) > 0),
                        key=lambda row: row.ref))


def _loyalty_choice_source(effect, actor):
    source = effect.get("source")
    if (type(source) is not str or not source or source.startswith("$")
            or FrozenMap(effect) != FrozenMap(loyalty_impulse_choice(actor, source))
            or type(effect[LOYALTY_IMPULSE_CHOICE_FIELD]) is not int):
        raise SemanticChoiceError("Loyalty removal requires the exact controller and original ability source")
    return source


def prepare_loyalty_impulse_choice(effect, context):
    actor = context.actor
    if actor != context.stack_controller or actor not in context.query.active_seats:
        raise SemanticChoiceError("The resolving controller chooses the loyalty counter recipients")
    _loyalty_choice_source(effect, actor)
    rows = _loyalty_removal_candidates(context.query, actor)
    if not rows:
        return SemanticChoicePreparation(None, FrozenMap(effect),
            auto_continue=AutoContinue(reason="No controlled permanent has a loyalty counter."))
    candidates = {row.ref: ContinuousObjectIdentity(row.object_id, row.logical_object_id).to_dict() for row in rows}
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose any number of permanents you control to remove one loyalty counter from each.",
            choice=ObjectChoice(field_name="objects", legal_refs=tuple(candidates), zones=("battlefield",),
                                minimum=0, maximum=len(candidates), optional=True, controller_relation="actor"),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"],
                "objects": [{"id": row.ref, "name": row.printed_name} for row in rows]}),
        ),
        continuation_effect=FrozenMap({**effect, LOYALTY_IMPULSE_CANDIDATES_FIELD: candidates}),
    )


def complete_loyalty_impulse_choice(continuation, response, query):
    actor = continuation.semantic_frame.controller
    effect = continuation.effect
    saved = effect.get(LOYALTY_IMPULSE_CANDIDATES_FIELD)
    source = _loyalty_choice_source(
        {key: value for key, value in effect.items() if key != LOYALTY_IMPULSE_CANDIDATES_FIELD}, actor,
    )
    if actor not in query.active_seats or not isinstance(saved, Mapping) or not saved:
        raise SemanticChoiceError("The resolving choice lost its loyal permanents or chooser")
    refs = response.get("objects")
    if (not isinstance(refs, (tuple, list)) or any(type(ref) is not str or ref not in saved for ref in refs)
            or len(set(refs)) != len(refs)):
        raise SemanticChoiceError("Choose distinct offered permanents or choose none")
    if not refs:
        return SemanticChoiceCompletion()
    current = {row.ref: row for row in _loyalty_removal_candidates(query, actor)}
    ordered = sorted(refs)
    try:
        identities = tuple(ContinuousObjectIdentity.from_dict(saved[ref]) for ref in ordered)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if any(ref not in current or (current[ref].object_id, current[ref].logical_object_id)
           != (identity.object_id, identity.logical_object_id) for ref, identity in zip(ordered, identities, strict=True)):
        raise SemanticChoiceError("A selected loyalty counter recipient changed incarnation or control")
    return SemanticChoiceCompletion(intents=(LoyaltyRemovalForImpulseIntent(actor, identities, source),))


def commit_loyalty_for_impulse(host, intent: LoyaltyRemovalForImpulseIntent):
    from ..impulse_access_model import loyalty_removal_impulse_effect
    from ..rules.committed_quantity_followups import CommittedQuantityFollowup

    host._require_seat(intent.actor, in_game=True)
    removals = []
    for identity in intent.selected:
        card = host.state.cards.get(identity.object_id)
        if (card is None or card.logical_object_id != identity.logical_object_id
                or card.zone != "battlefield" or card.controller != intent.actor or card.phased_out):
            raise GameRuleError("A selected loyalty counter recipient changed before removal")
        removals.append(CounterRemoval(card.object_id, "loyalty", 1,
                            expected_logical_object_id=identity.logical_object_id))
    try:
        transitions = commit_counter_removals(host, plan_counter_removals(host, removals))
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    count = 0
    for transition in transitions:
        amount = -transition.applied_delta
        if not amount:
            continue
        count += amount
        result = AllCounterRemovalResult(transition.subject_id, (("loyalty", amount),))
        host._record_all_removed_counters(
            result, host.state.cards[transition.subject_id], actor=intent.actor, source_ref=intent.source_ref,
        )
    return CommittedQuantityFollowup((FrozenMap(loyalty_removal_impulse_effect(count)),) if count else ())


def record_counter_removal(host, intent: RemoveCountersIntent, card, result: CounterRemovalResult) -> None:
    host._log(
        intent.actor,
        "permanent.counter",
        (
            f"{card.ref} {result.counter_name} changed by "
            f"{-result.removed}."
        ),
        {
            "object": card.ref,
            "counter": result.counter_name,
            "requested_delta": -result.requested,
            "delta": -result.removed,
            "before": result.before,
            "after": result.after,
            "source": intent.source_ref,
        },
        importance=1,
        changed_objects=([card.object_id] if result.removed else []),
    )
    if (
        result.counter_name == "defense"
        and result.before > 0
        and result.after == 0
    ):
        host._queue_siege_defeated_trigger(card)
