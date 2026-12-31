from __future__ import annotations

from dataclasses import replace
from .optional_entry_tap_proliferate import execute_completion_with_entry_tap, is_committed_entry_tap_followup
from ..rules.time_travel import TimeTravelIntent
from ..semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent
from ..bounded_hand_cast_model import ResolveBoundedHandCastIntent
from ..resolving_cast_budget_model import ResolveBudgetedCastIntent
from ..semantic_runtime.counter_movement_intent import COUNTER_MOVEMENT_INTENT_TYPES, CounterMovementIntent
from ..discover_model import DiscoverCastIntent
from ..fixed_top_exile import ResolvingExileLandPlayIntent
from ..rules.shared_type_library_play_model import ResolvingSharedTypeLibraryPlayIntent
from ..rules.qualified_library_cast import ResolveQualifiedLibraryCastIntent
from ..rules.named_card_copy import SettleNamedCardCopyIntent
from ..drawing.captured_hand import ResolveCapturedDrawCastIntent
from ..targeted_graveyard_cast_model import GraveyardCastIntent
from .linked_resolution_intents import LINKED_RESOLUTION_INTENT_TYPES
from ..semantic_runtime.champion_intent import CHAMPION_INTENT_TYPES

from typing import Any, Mapping, Protocol, Sequence

from ..replacement.immutable import FrozenMap, thaw_value
from ..replacement_effects import (
    ReplacementChoiceRequired,
    ReplacementContinuation,
    ReplacementEffectError,
    replacement_choice_payload,
)
from ..counter_placement import (
    CounterPlacementError,
    validate_counter_event_subjects,
)
from ..semantic_runtime import (
    IntentPlan,
    CreateTokenIntent,
    LifeChangeIntent,
    LibrarySelectionIntent,
    MoveObjectsSimultaneouslyIntent,
    PlaceCounterBatchIntent,
    PlaceCountersIntent,
    PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent,
    ProliferateIntent,
    SurveilLibraryIntent,
    ZoneMoveIntent,
)
from .defaults import default_semantic_choice_registry
from .intent_replacement import (
    counter_intent_identity,
    semantic_intent_identity,
    serialized_replacement_selections,
    validate_counter_intent_identity,
    validate_semantic_intent_identity,
    with_replacement_selections,
)
from .model import (
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
)
from .destruction_intent_identity import DESTRUCTION_INTENT_TYPES
from ..composition_order_model import CompositionOrderChoiceRequired


_PILOT_ROLE = "pilot"


class SemanticCounterCoordinationHost(Protocol):
    state: Any
    permissions: Any

    def _validate_semantic_frame(
        self, frame: Mapping[str, Any], item: Any
    ) -> None: ...

    def _semantic_choice_query(
        self,
        actor: str,
        *,
        response: Mapping[str, Any] | None = None,
        effect: Mapping[str, Any] | None = None,
        source_ref: str | None = None,
        stack_item: Any | None = None,
    ) -> Any: ...

    def _continue_resolution(
        self,
        *,
        stack_ref: str,
        effects: Sequence[Mapping[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int = 0,
    ) -> None: ...


def _serialized_selections(
    selections: Sequence[str | FrozenMap | Mapping[str, Any]],
) -> list[str | dict[str, Any]]:
    return [
        value if isinstance(value, str) else thaw_value(value)
        for value in selections
    ]


def _issue_counter_replacement_choice(
    host: SemanticCounterCoordinationHost,
    *,
    continuation: SemanticChoiceContinuation,
    actor: str,
    response: Mapping[str, Any],
    intent: PlaceCountersIntent,
    intent_index: int,
    selections: Sequence[str | FrozenMap | Mapping[str, Any]],
    required: ReplacementChoiceRequired,
) -> None:
    pending = required.pending
    seat = pending.choice.chooser
    context = replacement_choice_payload(pending, required.effects)
    host.permissions.issue(
        kind="replacement.order",
        role=_PILOT_ROLE,
        actors=[seat],
        allowed_actions=["choose"],
        payload_by_actor={seat: context},
        continuation={
            "replacement_resume_kind": "semantic_counter_completion",
            "semantic_choice_continuation": continuation.to_dict(),
            "semantic_choice_actor": actor,
            "semantic_choice_response": dict(response),
            "intent_index": intent_index,
            "counter_intent": counter_intent_identity(intent),
            "replacement_selections": _serialized_selections(selections),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                effect.to_dict() for effect in required.effects
            ],
        },
    )


def _issue_semantic_intent_replacement_choice(
    host: SemanticCounterCoordinationHost,
    *,
    continuation: SemanticChoiceContinuation,
    actor: str,
    response: Mapping[str, Any],
    intent: (
        PlaceCountersOnSetIntent
        | CounterMovementIntent
        | LifeChangeIntent
        | PlaceCounterBatchIntent
        | PlaceCountersOnTargetsIntent
        | PlacePlayerCountersIntent
        | TimeTravelIntent
        | ProliferateIntent
        | MoveObjectsSimultaneouslyIntent
        | ZoneMoveIntent
        | CreateTokenIntent
    ),
    intent_index: int,
    required: ReplacementChoiceRequired,
    completed_choice: Mapping[str, Any] | None = None,
) -> None:
    intent_kind, identity = semantic_intent_identity(intent)
    pending = required.pending
    chooser = pending.choice.chooser
    host.permissions.issue(
        kind="replacement.order",
        role=_PILOT_ROLE,
        actors=[chooser],
        allowed_actions=["choose"],
        payload_by_actor={
            chooser: replacement_choice_payload(pending, required.effects)
        },
        continuation={
            "replacement_resume_kind": "semantic_intent_completion",
            "semantic_choice_continuation": continuation.to_dict(),
            "semantic_choice_actor": actor,
            "semantic_choice_response": dict(response),
            "intent_index": 0 if completed_choice is not None else intent_index,
            "semantic_intent_kind": intent_kind,
            "semantic_intent": identity,
            **({'completed_choice':dict(completed_choice)} if completed_choice is not None else {}),
            "replacement_selections": serialized_replacement_selections(
                intent.replacement_selections
            ),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                effect.to_dict() for effect in required.effects
            ],
        },
    )


def _source_ref(host: SemanticCounterCoordinationHost, item: Any) -> str | None:
    object_id = item.source_object_id or item.card_object_id or ""
    source = host.state.cards.get(object_id)
    return source.ref if source is not None else None


def _with_committed_quantity_followup(host, completion, intent, index, result, *, effect):
    from dataclasses import replace
    from ..fixed_counter_movement_model import SOURCE_GIVES_COUNTERS_THEN_DRAW
    from ..rules.committed_quantity_followups import CommittedQuantityFollowup
    from ..rules.counter_movement import COUNTER_MOVEMENT_DRAW
    from ..counter_removal import LoyaltyRemovalForImpulseIntent
    from ..impulse_access_model import validate_loyalty_removal_impulse
    from ..rules.loyalty_spell_results import is_loyalty_impulse_choice
    from ..rules.saga_lore_reward import (
        FIELD as SAGA_LORE_REWARD_FIELD, SagaLoreRewardIntent, saga_lore_reward_effect,
    )
    from ..semantic_runtime.composition_intent import ResumeCompositionOrderIntent
    from ..semantic_runtime.graveyard_exile_result_intent import GraveyardExileLifeResultIntent
    from ..semantic_runtime.counter_movement_intent import MoveCounterSetIntent

    from ..discard_result_model import (
        DiscardWholeHandsResultIntent, IntentResultPlayerDraws, PlayerDiscardCounts, SelectedLandDiscardCounterDraws,
        is_ordered_group_discard,
    )

    from ..rules.surveil_nonland_return import FIELD as RECOVERY_FIELD, graveyard_recovery_effects, is_recovery_surveil, validate_recovery_surveil

    if is_recovery_surveil(effect):
        if (not isinstance(intent, SurveilLibraryIntent) or index != 0 or len(completion.intents) != 1
                or completion.prepend_effects or completion.repeat_effect is not None):
            raise SemanticChoiceError("Surveil recovery requires its final committed arrangement")
        scope = {key: effect.get(key) for key in ("op", "player", "count", RECOVERY_FIELD)}
        try:
            validate_recovery_surveil(scope, intent.actor)
            effects = graveyard_recovery_effects(host, intent, result)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return replace(completion, prepend_effects=effects)
    if (isinstance(intent, DiscardWholeHandsResultIntent) and intent.graveyard_orders is not None
            and intent.require_graveyard_order):
        if not isinstance(result, PlayerDiscardCounts) or index != len(completion.intents) - 1:
            raise SemanticChoiceError("An ordered discard requires its exact committed result")
        if is_ordered_group_discard(effect):
            return completion
        if intent.selected_types:
            from ..discard_result_model import DiscardTypeSpirits
            effects = DiscardTypeSpirits(0, "own").resolved_effects(result)
        elif effect.get("schema_version") == 9:
            from ..discard_result_model import RedDiscardDraws
            effects = RedDiscardDraws(0, "own", 1).resolved_effects(result)
        else:
            binding = SelectedLandDiscardCounterDraws if intent.selected_lands else IntentResultPlayerDraws
            effects = binding(0, "own").resolved_effects(result)
        return replace(completion, prepend_effects=(*effects, *completion.prepend_effects))
    if isinstance(intent, ProliferateIntent) and intent.choose_phase_out:
        from ..rules.proliferate_phase_out import counter_phase_choice_receipts

        if (not isinstance(result, CommittedQuantityFollowup) or len(result.effects) > 1
                or index != len(completion.intents) - 1):
            raise SemanticChoiceError("A Proliferate choice needs its committed phase-out result")
        for effect in result.effects:
            try:
                counter_phase_choice_receipts(effect)
            except (KeyError, TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        return replace(completion, prepend_effects=(*result.effects, *completion.prepend_effects))
    if not isinstance(result, CommittedQuantityFollowup):
        return completion
    allowed_parent = isinstance(intent, (ResumeCompositionOrderIntent, GraveyardExileLifeResultIntent))
    allowed_parent = allowed_parent or is_committed_entry_tap_followup(effect, intent, result)
    if isinstance(intent, MoveCounterSetIntent) and intent.mode == SOURCE_GIVES_COUNTERS_THEN_DRAW:
        allowed_parent = result.effects == (COUNTER_MOVEMENT_DRAW,)
    if isinstance(intent, SagaLoreRewardIntent):
        allowed_parent = SAGA_LORE_REWARD_FIELD in effect and len(result.effects) <= 1
        for bound in result.effects:
            count, source = bound.get("amount"), bound.get("source")
            if (type(source) is not str or not source or type(count) is not int
                    or not 1 <= count <= len(intent.selected) or bound != saga_lore_reward_effect(source, count)):
                raise SemanticChoiceError("Lore reward lost the original source or committed counter total")
    if isinstance(intent, LoyaltyRemovalForImpulseIntent):
        allowed_parent = is_loyalty_impulse_choice(effect) and len(result.effects) <= 1
        for followup in result.effects:
            try:
                validate_loyalty_removal_impulse(followup)
            except (TypeError, ValueError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
    from ..semantic_runtime.tokens_counters_04_runtime import VAULT_112_CH3_OP, Vault112PayShuffleExileIntent
    if isinstance(intent, Vault112PayShuffleExileIntent):
        allowed_parent = (
            effect.get("op") == VAULT_112_CH3_OP
            and len(result.effects) <= 1
            and all(f.get("op") == VAULT_112_CH3_OP and f.get("stage") == "play" for f in result.effects)
        )
    if not allowed_parent or index != len(completion.intents) - 1:
        raise SemanticChoiceError("A committed result follow-up needs its exact final typed parent")
    return replace(completion, prepend_effects=(*result.effects, *completion.prepend_effects))


def _resolve_expected_completion_identity(
    expected_counter_intent: Mapping[str, Any] | None,
    expected_intent_kind: str | None,
    expected_intent: Mapping[str, Any] | None,
) -> tuple[str | None, Any]:
    if expected_counter_intent is not None and (
        expected_intent_kind is not None or expected_intent is not None
    ):
        raise SemanticChoiceError("Semantic completion has competing identities")
    if expected_counter_intent is not None:
        return "place_counters", validate_counter_intent_identity(expected_counter_intent)
    if expected_intent_kind is not None or expected_intent is not None:
        if expected_intent_kind is None or expected_intent is None:
            raise SemanticChoiceError(
                "Semantic completion intent identity is incomplete"
            )
        return expected_intent_kind, validate_semantic_intent_identity(
            expected_intent_kind, expected_intent
        )
    return None, None


def _execute_single_completion_intent(
    host: SemanticCounterCoordinationHost,
    *,
    item: Any,
    continuation: SemanticChoiceContinuation,
    actor: str,
    response: Mapping[str, Any],
    completion: SemanticChoiceCompletion,
    intents: tuple[Any, ...],
    index: int,
    intent: Any,
    blight_choice: Any,
) -> tuple[SemanticChoiceCompletion, bool]:
    from ..conditional_exile_return import defer_conditional_cost_returns
    from ..rules.casting.assist_costs import ASSIST_HELPER_FIELD
    from ..targeted_graveyard_cast_model import any_type_paid_graveyard_cast
    from .blight import BlightCompleted, dispatch_blight_completions

    with defer_conditional_cost_returns() as waiting:
        if (isinstance(intent, GraveyardCastIntent) and any_type_paid_graveyard_cast(intent.effect)
                and ASSIST_HELPER_FIELD in intent.response and intent.assist_payment is None):
            from .completed_choice import encode_remaining_completion
            from .targeted_graveyard_cast import execute_targeted_graveyard_cast

            start = replace(completion, intents=(*intents[:index], intent, *intents[index + 1:]))
            saved = encode_remaining_completion(continuation, actor, response, start, index)
            result = execute_targeted_graveyard_cast(host, intent, assist_choice=FrozenMap(saved))
        else:
            result = execute_completion_with_entry_tap(
                host,
                item,
                continuation.effect,
                IntentPlan(
                    operation=str(continuation.effect.get("op") or ""),
                    handler_id=continuation.handler_id,
                    intents=(intent,),
                ),
            )
    if index == 0 and blight_choice is not None:
        # CR 701.68d. Replacement suspension skips this point. A successful
        # placement with zero surviving counter events still completes Blight.
        dispatch_blight_completions(host, (BlightCompleted(blight_choice, intent.amount),))
    if continuation.effect.get("op") == "choose_mana":
        from .resolution_mana import record_optional_target_mana_committed

        record_optional_target_mana_committed(host, item, actor, continuation.effect, intent, result)
    completion = _with_committed_quantity_followup(
        host, completion, intent, index, result, effect=continuation.effect
    )
    if waiting:
        from .completed_choice import encode_remaining_completion, finish_choice_intent_returns

        saved = encode_remaining_completion(continuation, actor, response, completion, index + 1)
        if finish_choice_intent_returns(host, waiting, saved):
            return completion, True
    return completion, False


def _handle_completion_replacement_required(
    host: SemanticCounterCoordinationHost,
    *,
    continuation: SemanticChoiceContinuation,
    actor: str,
    response: Mapping[str, Any],
    completion: SemanticChoiceCompletion,
    intent: Any,
    index: int,
    committed_completion: bool,
    required: ReplacementChoiceRequired,
) -> None:
    if isinstance(intent, PlaceCountersIntent):
        _issue_counter_replacement_choice(
            host,
            continuation=continuation,
            actor=actor,
            response=response,
            intent=intent,
            intent_index=index,
            selections=intent.replacement_selections,
            required=required,
        )
        return
    if isinstance(
        intent,
        (
            *DESTRUCTION_INTENT_TYPES,
            *CHAMPION_INTENT_TYPES,
            DiscoverCastIntent,
            ResolvingExileLandPlayIntent,
            ResolvingSharedTypeLibraryPlayIntent,
            ResolveQualifiedLibraryCastIntent,
            SettleNamedCardCopyIntent,
            ResolveCapturedDrawCastIntent,
            ResolveBoundedHandCastIntent,
            ResolveBudgetedCastIntent,
            GraveyardCastIntent,
            *LINKED_RESOLUTION_INTENT_TYPES,
            PlaceCountersOnSetIntent,
            *COUNTER_MOVEMENT_INTENT_TYPES,
            LifeChangeIntent,
            LifeGainCostBatchIntent,
            PlaceCounterBatchIntent,
            PlaceCountersOnTargetsIntent,
            PlacePlayerCountersIntent,
            TimeTravelIntent,
            ProliferateIntent,
            MoveObjectsSimultaneouslyIntent,
            SurveilLibraryIntent,
            LibrarySelectionIntent,
            ZoneMoveIntent,
            CreateTokenIntent,
        ),
    ):
        from .completed_choice import encode_remaining_completion

        saved = (
            encode_remaining_completion(continuation, actor, response, completion, index)
            if index or committed_completion
            else None
        )
        _issue_semantic_intent_replacement_choice(
            host,
            continuation=continuation,
            actor=actor,
            response=response,
            intent=intent,
            intent_index=index,
            required=required,
            completed_choice=saved,
        )
        return
    raise required


def continue_semantic_completion(
    host: SemanticCounterCoordinationHost,
    *,
    item: Any,
    continuation: SemanticChoiceContinuation,
    actor: str,
    response: Mapping[str, Any],
    completion: SemanticChoiceCompletion,
    start_index: int = 0,
    replacement_selections: Sequence[
        str | FrozenMap | Mapping[str, Any]
    ] = (),
    expected_counter_intent: Mapping[str, Any] | None = None,
    expected_intent_kind: str | None = None,
    expected_intent: Mapping[str, Any] | None = None,
    committed_completion: bool = False,
    copy_replacements_applied: bool = False,
) -> bool:
    """Execute a completion, suspending supported intents before mutation."""

    from ..semantic_runtime.triggered_token_movement import seal_triggered_token_move_intents

    intents = seal_triggered_token_move_intents(host, item, completion.intents)
    if type(start_index) is not int or start_index < 0 or start_index > len(intents):
        raise SemanticChoiceError("Semantic completion intent index is invalid")
    if (not copy_replacements_applied and start_index == 0 and not replacement_selections
            and expected_counter_intent is None and expected_intent_kind is None and expected_intent is None):
        from ..selection.prepared_spell_copy_batch import begin_prepared_spell_copy_batch

        if begin_prepared_spell_copy_batch(host, item, continuation, actor, response, completion):
            return False
    expected_kind, expected = _resolve_expected_completion_identity(
        expected_counter_intent, expected_intent_kind, expected_intent
    )
    from ..rules.casting.assist_payment import AssistCastStart, issue_assist_choice
    from .blight import pending_blight_selection

    blight_choice = None
    if start_index == 0 and intents:
        def blight_query():
            return host._semantic_choice_query(
                actor, effect=continuation.effect, response=response,
                source_ref=_source_ref(host, item), stack_item=item,
            )

        blight_choice = pending_blight_selection(blight_query, continuation, actor, response, intents)

    for index in range(start_index, len(intents)):
        intent = intents[index]
        selections = replacement_selections if index == start_index else ()
        if selections or expected is not None:
            actual_kind, identity = semantic_intent_identity(intent)
            if expected is not None and (
                actual_kind != expected_kind or identity != expected
            ):
                raise SemanticChoiceError(
                    "Semantic completion intent changed before replacement resume"
                )
            intent = with_replacement_selections(intent, selections)
        try:
            completion, suspended = _execute_single_completion_intent(
                host,
                item=item,
                continuation=continuation,
                actor=actor,
                response=response,
                completion=completion,
                intents=intents,
                index=index,
                intent=intent,
                blight_choice=blight_choice,
            )
            if suspended:
                return False
        except AssistCastStart as required:
            issue_assist_choice(host, required.frame)
            return False
        except CompositionOrderChoiceRequired as required:
            from ..composition_ordering import suspend_composition_completion
            return suspend_composition_completion(host,item,continuation,completion,index,intent,required)
        except ReplacementChoiceRequired as required:
            _handle_completion_replacement_required(
                host,
                continuation=continuation,
                actor=actor,
                response=response,
                completion=completion,
                intent=intent,
                index=index,
                committed_completion=committed_completion,
                required=required,
            )
            return False
        expected = None
        replacement_selections = ()
    return _continue_completed_choice_resolution(host, continuation, completion)


def _continue_completed_choice_resolution(host, continuation, completion):
    if not any(candidate.ref == continuation.stack_ref for candidate in host.state.stack):
        return True
    from .manifest import commit_manifest_dread
    commit_manifest_dread(host, continuation.effect)
    remaining = [
        *(thaw_value(value) for value in completion.prepend_effects),
        *(thaw_value(value) for value in continuation.remaining),
    ]
    if completion.repeat_effect is not None:
        remaining.insert(0, thaw_value(completion.repeat_effect))
    host._continue_resolution(
        stack_ref=continuation.stack_ref,
        effects=remaining,
        destination=continuation.destination,
        note=continuation.note,
        instruction_pointer=(
            continuation.semantic_frame.instruction_pointer + 1
        ),
    )
    return True


def resume_semantic_counter_completion(
    host: SemanticCounterCoordinationHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    try:
        raw_continuation = restored.thaw_semantic_choice_continuation()
        response = restored.thaw_semantic_choice_response()
        expected_intent = validate_counter_intent_identity(
            restored.thaw_counter_intent()
        )
        validate_counter_event_subjects(host, restored.batch.events)
        registry = default_semantic_choice_registry()
        handler, continuation = registry.decode_continuation(raw_continuation)
        item = next(
            (
                candidate
                for candidate in host.state.stack
                if candidate.ref == continuation.stack_ref
            ),
            None,
        )
        if item is None:
            raise SemanticChoiceError(
                "Semantic counter continuation stack object no longer exists"
            )
        host._validate_semantic_frame(
            continuation.semantic_frame.to_dict(), item
        )
        actor = restored.semantic_choice_actor
        from .engine_coordination import require_saved_trigger_choice

        require_saved_trigger_choice(host, item, continuation, actor, registry=registry, handler=handler)
        completion = handler.complete(
            continuation,
            response,
            host._semantic_choice_query(
                actor,
                response=response,
                effect=continuation.effect,
                source_ref=_source_ref(host, item),
                stack_item=item if expected_intent.get("effect_generated") is False else None,
            ),
        )
        continue_semantic_completion(
            host,
            item=item,
            continuation=continuation,
            actor=actor,
            response=response,
            completion=completion,
            start_index=restored.intent_index,
            replacement_selections=(
                *restored.replacement_selections,
                selection,
            ),
            expected_counter_intent=expected_intent,
        )
    except (
        CounterPlacementError,
        SemanticChoiceError,
        ReplacementEffectError,
    ) as exc:
        raise error_type(str(exc)) from exc


def resume_semantic_intent_completion(
    host: SemanticCounterCoordinationHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    try:
        raw_continuation = restored.thaw_semantic_choice_continuation()
        response = restored.thaw_semantic_choice_response()
        expected_intent = restored.thaw_semantic_intent()
        registry = default_semantic_choice_registry()
        handler, continuation = registry.decode_continuation(raw_continuation)
        item = next(
            (
                candidate
                for candidate in host.state.stack
                if candidate.ref == continuation.stack_ref
            ),
            None,
        )
        if item is None:
            raise SemanticChoiceError(
                "Semantic intent continuation stack object no longer exists"
            )
        host._validate_semantic_frame(
            continuation.semantic_frame.to_dict(), item
        )
        actor = restored.semantic_choice_actor
        from .engine_coordination import require_saved_trigger_choice

        require_saved_trigger_choice(
            host, item, continuation, actor, registry=registry, handler=handler, suspended=restored,
        )
        if restored.completed_choice is None:
            completion = handler.complete(continuation,response,host._semantic_choice_query(
                actor,response=response,effect=continuation.effect,source_ref=_source_ref(host,item),stack_item=item))
        else:
            from .completed_choice import validated_remaining_completion
            completion=validated_remaining_completion(thaw_value(restored.completed_choice),
                continuation=continuation.to_dict(),actor=actor,response=response,
                intent_kind=restored.semantic_intent_kind,intent=expected_intent)
        continue_semantic_completion(
            host,
            item=item,
            continuation=continuation,
            actor=actor,
            response=response,
            completion=completion,
            start_index=restored.intent_index,
            replacement_selections=(
                *restored.replacement_selections,
                selection,
            ),
            expected_intent_kind=restored.semantic_intent_kind,
            expected_intent=expected_intent,
            committed_completion=restored.completed_choice is not None,
        )
    except (SemanticChoiceError, ReplacementEffectError) as exc:
        raise error_type(str(exc)) from exc
