"""Resolve the original attacking source's counted Saga counter choice."""

from collections.abc import Mapping

from _quorune_rules_native import native_can_harvest_saga_lore, native_saga_lore_reward_count

from ..continuous_effect_model import ContinuousObjectIdentity
from ..counter_removal import (
    AllCounterRemovalResult, CounterRemoval, CounterRemovalError,
    commit_counter_removal_effect, plan_counter_removal_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from ..rules.saga_lore_reward import (
    OFFERED, SagaLoreRewardIntent, saga_lore_reward_effect, saga_lore_reward_program_dependencies, validate_saga_lore_reward,
)
from .model import AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest
from .model import automatic_preparation, intent_completion, requested_preparation


def _candidates(query, actor):
    return tuple(sorted((
        row for row in query.objects(zones=("battlefield",), controller=actor)
        if not row.phased_out and native_can_harvest_saga_lore(row.subtypes, row.counters.get("lore", 0))
    ), key=lambda row: row.ref))


def prepare_saga_lore_reward(effect, context):
    actor = context.actor
    item = context.query.stack_object(context.stack_ref)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or actor != context.stack_controller):
        raise SemanticChoiceError("Lore removal belongs to the original resolving attack trigger")
    try:
        validate_saga_lore_reward(effect, actor)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    rows = _candidates(context.query, actor)
    if not rows:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="No controlled Saga has a lore counter.",
        )
    offered = {row.ref: ContinuousObjectIdentity(row.object_id, row.logical_object_id).to_dict() for row in rows}
    return requested_preparation(
        prompt="Choose Sagas to remove a lore counter from.",
        choice=ObjectChoice(field_name="objects", legal_refs=tuple(offered), zones=("battlefield",),
                            minimum=0, maximum=len(offered), optional=True, controller_relation="actor"),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"],
            "objects": [{"id": row.ref, "name": row.printed_name} for row in rows]}),
        continuation_effect=FrozenMap({**effect, OFFERED: offered}),
    )


def complete_saga_lore_reward(continuation, response, query):
    actor = continuation.semantic_frame.controller
    item = query.stack_object(continuation.stack_ref)
    effect = dict(continuation.effect)
    offered = effect.pop(OFFERED, None)
    refs = response.get("objects")
    if (item is None or item.controller != actor or actor not in query.active_seats
            or not isinstance(offered, Mapping) or not isinstance(refs, (tuple, list))
            or any(type(ref) is not str or ref not in offered for ref in refs) or len(set(refs)) != len(refs)):
        raise SemanticChoiceError("Choose distinct offered Sagas, or choose none")
    if set(response) - {"action", "action_id", "reason", "choice_schema", "label", "objects"}:
        raise SemanticChoiceError("Lore removal cannot receive additional material")
    try:
        validate_saga_lore_reward(effect, actor)
        identities = tuple(ContinuousObjectIdentity.from_dict(offered[ref]) for ref in sorted(refs))
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    current = {row.ref: (row.object_id, row.logical_object_id) for row in _candidates(query, actor)}
    if any(current.get(ref) != (identity.object_id, identity.logical_object_id)
           for ref, identity in zip(sorted(refs), identities, strict=True)):
        raise SemanticChoiceError("An offered Saga changed control, counters, or incarnation")
    if not identities:
        return SemanticChoiceCompletion()
    return intent_completion(intent=SagaLoreRewardIntent(actor, continuation.stack_ref, identities))


def commit_saga_lore_reward(host, intent: SagaLoreRewardIntent):
    item = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.controller != intent.actor or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not saga_lore_reward_program_dependencies(program)):
        raise GameRuleError("Lore removal must commit in its original trusted attack trigger")
    source = host.state.cards.get(item.source_object_id or "")
    exact_source = (
        source is not None and source.zone == "battlefield" and not source.phased_out
        and source.logical_object_id == item.context.get("source_logical_object_id")
    )
    plans = []
    try:
        for identity in intent.selected:
            saga = host.state.cards.get(identity.object_id)
            if (saga is None or saga.logical_object_id != identity.logical_object_id
                    or saga.zone != "battlefield" or saga.controller != intent.actor or saga.phased_out
                    or not native_can_harvest_saga_lore(tuple(host._effective_type_parts(saga)[1]), saga.counters.get("lore", 0))):
                raise GameRuleError("A selected Saga changed before Lore removal")
            plans.append(plan_counter_removal_effect(host, CounterRemoval(
                saga.object_id, "lore", 1, expected_logical_object_id=saga.logical_object_id,
            )))
        removed = []
        for plan in plans:
            result = commit_counter_removal_effect(host, plan)
            removed.append(result.removed)
            if result.removed:
                saga = host.state.cards[plan.removal.object_id]
                host._record_all_removed_counters(
                    AllCounterRemovalResult(saga.object_id, (("lore", result.removed),)),
                    saga, actor=intent.actor, source_ref=source.ref if source is not None else None,
                )
        count = native_saga_lore_reward_count(removed, exact_source)
    except (CounterRemovalError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return CommittedQuantityFollowup((saga_lore_reward_effect(source.ref, count),) if count else ())
