from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Protocol, Sequence

from ..rules.graveyard_arrival_order import GraveyardArrivalChoiceRequired
from ..rules.batched_entry_choices import BatchEntryChoiceRequired

from ..replacement.immutable import FrozenMap, thaw_value
from ..replacement_effects import (
    ReplacementChoiceRequired,
    ReplacementContinuation,
    ReplacementEffectError,
    replacement_choice_payload,
)
from ..semantic_runtime import IntentPlan, execute_intent_plan
from ..semantic_runtime.executor import execute_prepared_composition_movement
from .defaults import default_semantic_choice_registry
from .intent_replacement import (
    semantic_intent_identity,
    serialized_replacement_selections,
    validate_semantic_intent_identity,
    with_replacement_selections,
)
from .model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


_PILOT_ROLE = "pilot"


class SemanticPreparationCoordinationHost(Protocol):
    state: Any
    permissions: Any

    def _semantic_choice_context(
        self,
        item: Any,
        actor: str,
        effect: Mapping[str, Any],
    ) -> Any: ...

    def _validate_semantic_frame(
        self, frame: Mapping[str, Any], item: Any
    ) -> None: ...

    def _continue_resolution(
        self,
        *,
        stack_ref: str,
        effects: Sequence[Mapping[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int = 0,
    ) -> None: ...


def _issue_preparation_replacement_choice(
    host: SemanticPreparationCoordinationHost,
    *,
    continuation: SemanticChoiceContinuation,
    actor: str,
    intent: Any,
    intent_index: int,
    required: ReplacementChoiceRequired,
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
            "replacement_resume_kind": "semantic_preparation",
            "semantic_choice_continuation": continuation.to_dict(),
            "semantic_choice_actor": actor,
            "intent_index": intent_index,
            "semantic_intent_kind": intent_kind,
            "semantic_intent": identity,
            "replacement_selections": serialized_replacement_selections(
                intent.replacement_selections
            ),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                effect.to_dict() for effect in required.effects
            ],
        },
    )


def issue_semantic_choice(
    host: SemanticPreparationCoordinationHost,
    continuation: SemanticChoiceContinuation,
    actor: str,
    payload: Mapping[str, Any],
    *,
    allowed_actions: Sequence[str] = ("choose",),
    simultaneous_actors: tuple[str, ...] = (),
) -> None:
    from ..selection.controlled_search import is_registered_library_search, search_control_payload

    scope = {}
    if is_registered_library_search(continuation.effect):
        item = next(candidate for candidate in host.state.stack if candidate.ref == continuation.stack_ref)
        scope = search_control_payload(host, item, actor, ("library",))
    from ..rules.secret_number_choices import OPERATION as PRIVATE_NUMBER_OPERATION
    from ..semantic_runtime.tokens_counters_04_runtime import VAULT_11_VOTE_OP

    is_private_number = continuation.effect.get("op") in {PRIVATE_NUMBER_OPERATION, VAULT_11_VOTE_OP}
    if bool(simultaneous_actors) != is_private_number or simultaneous_actors and tuple(allowed_actions) != ("choose",):
        raise SemanticChoiceError("Simultaneous requests require their typed private choice authority")
    from .defaults import default_semantic_choice_registry
    op_name = continuation.effect.get("op")
    choice_reg = default_semantic_choice_registry()
    if type(op_name) is str and op_name in choice_reg.operations:
        op_handler = choice_reg.handler_for_operation(op_name)
        if getattr(op_handler, "requires_round_responder", False) is True:
            round_player = continuation.effect.get("player")
            if type(round_player) is str and round_player:
                actor = round_player
    actors = simultaneous_actors or (actor,)
    decision = host.permissions.issue(
        kind="semantic.choice",
        role=_PILOT_ROLE,
        actors=list(actors),
        allowed_actions=list(allowed_actions),
        payload_by_actor={seat: dict(payload) for seat in actors},
        simultaneous=is_private_number,
        continuation={**continuation.to_dict(), **scope},
    )
    decision.continuation = {**continuation.with_pending_choice(decision.decision_id).to_dict(), **scope}


def _finish_preparation(
    host: SemanticPreparationCoordinationHost,
    *,
    continuation: SemanticChoiceContinuation,
    actor: str,
    preparation: SemanticChoicePreparation,
    committed_results: Mapping[int,Any],
) -> None:
    if preparation.auto_continue is not None:
        from .manifest import SHUFFLED_PILE, commit_manifest_dread, commit_shuffled_pile
        if (continuation.effect.get("op") == "manifest_card"
                and continuation.effect.get("mode") == SHUFFLED_PILE):
            if not commit_shuffled_pile(
                host, continuation.effect, pointer=continuation.semantic_frame.instruction_pointer,
                remaining=[thaw_value(value) for value in continuation.remaining],
                destination=continuation.destination, note=continuation.note,
            ):
                return
        else:
            commit_manifest_dread(host, continuation.effect)
        host._continue_resolution(
            stack_ref=continuation.stack_ref,
            effects=[
                *(
                    thaw_value(value)
                    for value in preparation.auto_continue.resolved_effects(committed_results)
                ),
                *(thaw_value(value) for value in continuation.remaining),
            ],
            destination=continuation.destination,
            note=continuation.note,
            instruction_pointer=(
                continuation.semantic_frame.instruction_pointer + 1
            ),
        )
        return
    if preparation.request is None:
        raise SemanticChoiceError("Semantic preparation has no resume path")
    from .public_library_pile_departure import pile_concession_offer
    from .fame_fortune import fame_fortune_concession_offer

    payload = preparation.request.payload()
    actions = ["choose"]
    from .hidden_hand_guess import hidden_hand_guess_concession_offer
    from .planar_vote import concession_offer
    from ..rules.opponent_event_mana_payment import payment_concession_offer

    concession = (pile_concession_offer(host, continuation, actor)
                  or hidden_hand_guess_concession_offer(host, continuation, actor)
                  or concession_offer(host, continuation, actor)
                  or fame_fortune_concession_offer(host, continuation, actor)
                  or payment_concession_offer(host, continuation, actor))
    if concession is not None:
        payload["legal_actions"].append(concession)
        actions.append("concede")
    issue_semantic_choice(host, continuation, actor, payload, allowed_actions=actions,
                          simultaneous_actors=preparation.request.simultaneous_actors)


def _begin_automatic_copy_batch(host, continuation, actor, preparation, intents):
    from ..selection.prepared_spell_copy_batch import begin_prepared_spell_copy_batch, begin_repeated_spell_copy_batch

    if not intents:
        return begin_repeated_spell_copy_batch(host, actor, continuation, preparation)
    from ..semantic_runtime.intents import CopyStackItemIntent
    from .model import SemanticChoiceCompletion

    if not all(isinstance(intent, CopyStackItemIntent) for intent in intents):
        return False
    item = next((row for row in host.state.stack if row.ref == continuation.stack_ref), None)
    if item is None:
        return False
    completion = SemanticChoiceCompletion(
        intents=intents, prepend_effects=preparation.auto_continue.resolved_effects({}),
    )
    return begin_prepared_spell_copy_batch(host, item, continuation, actor, {}, completion)


def continue_semantic_preparation(
    host: SemanticPreparationCoordinationHost,
    *,
    continuation: SemanticChoiceContinuation,
    actor: str,
    preparation: SemanticChoicePreparation,
    start_index: int = 0,
    replacement_selections: Sequence[
        str | FrozenMap | Mapping[str, Any]
    ] = (),
    expected_intent_kind: str | None = None,
    expected_intent: Mapping[str, Any] | None = None,
    apnap_order: Any = None,
) -> bool:
    """Commit preparation intents, suspending before replaceable mutation."""

    from ..semantic_runtime.triggered_token_movement import seal_triggered_token_move_intents

    parent = next((row for row in host.state.stack if row.ref == continuation.stack_ref), None)
    intents = seal_triggered_token_move_intents(host, parent, preparation.preparation_intents)
    if type(start_index) is not int or start_index < 0 or start_index > len(intents):
        raise SemanticChoiceError("Semantic preparation intent index is invalid")
    expected = None
    if expected_intent_kind is not None or expected_intent is not None:
        if expected_intent_kind is None or expected_intent is None:
            raise SemanticChoiceError(
                "Semantic preparation intent identity is incomplete"
            )
        expected = validate_semantic_intent_identity(
            expected_intent_kind, expected_intent
        )
        if start_index >= len(intents):
            raise SemanticChoiceError(
                "Semantic preparation intent disappeared before replacement resume"
            )
    if (start_index == 0 and preparation.request is None and preparation.auto_continue is not None
            and _begin_automatic_copy_batch(host, continuation, actor, preparation, intents)):
        return False
    committed_results={}
    for index in range(start_index, len(intents)):
        intent = intents[index]
        selections = replacement_selections if index == start_index else ()
        if selections or expected is not None:
            actual_kind, actual_identity = semantic_intent_identity(intent)
            if expected is not None and (
                actual_kind != expected_intent_kind or actual_identity != expected
            ):
                raise SemanticChoiceError(
                    "Semantic preparation intent changed before replacement resume"
                )
            intent = with_replacement_selections(intent, selections)
        try:
            from ..conditional_exile_return import defer_conditional_cost_returns
            from .apnap_commit import APNAP_OBJECT_COMMIT_HANDLER_ID

            prepared_composition = None
            if index == 0 and continuation.handler_id == APNAP_OBJECT_COMMIT_HANDLER_ID:
                from .apnap_composition import prepare_apnap_composition_movement

                prepared_composition, waiting_for_order = prepare_apnap_composition_movement(
                    host, continuation, intent, apnap_order,
                )
                if waiting_for_order:
                    return False
            with defer_conditional_cost_returns() as waiting:
                plan = IntentPlan(
                    operation=str(continuation.effect.get("op") or ""), handler_id=continuation.handler_id, intents=(intent,),
                )
                committed_results[index] = (
                    execute_intent_plan(host, plan) if prepared_composition is None
                    else execute_prepared_composition_movement(host, plan, prepared_composition)
                )
            if waiting:
                from .completed_choice import encode_preparation_after_commit,finish_choice_intent_returns
                saved=encode_preparation_after_commit(continuation,actor,preparation,intents[index+1:],committed_results)
                if finish_choice_intent_returns(host,waiting,saved):return False
        except BatchEntryChoiceRequired as required:
            from ..semantic_runtime.revealed_remainder_intent import RevealedBattlefieldMoveIntent
            from .revealed_entry_choices import prepare_revealed_entry_choice

            if not isinstance(intent, RevealedBattlefieldMoveIntent):
                raise
            owner, waiting_entry = prepare_revealed_entry_choice(
                host, continuation, intent, required, index=index, count=len(intents),
            )
            _finish_preparation(
                host, continuation=replace(continuation, effect=waiting_entry.continuation_effect),
                actor=owner, preparation=waiting_entry, committed_results={},
            )
            return False
        except GraveyardArrivalChoiceRequired as required:
            from ..semantic_runtime.library_selection_intent import LibrarySelectionIntent
            from ..semantic_runtime.revealed_remainder_intent import RevealedRemainderMoveIntent
            from ..semantic_runtime.opponent_land_prefix_intent import OpponentLandPrefixMoveIntent
            if isinstance(intent, OpponentLandPrefixMoveIntent):
                from .opponent_land_prefix import prepare_opponent_prefix_order as prepare_order
            elif isinstance(intent, RevealedRemainderMoveIntent):
                from ..rules.cast_x_reveal_creatures import OPERATION as CAST_X_REVEAL

                if continuation.effect.get("op") == CAST_X_REVEAL:
                    from .cast_x_reveal_creatures import prepare_cast_x_graveyard_order as prepare_order
                else:
                    from .announced_permanent_reveal import prepare_revealed_remainder_order as prepare_order
            elif isinstance(intent, LibrarySelectionIntent):
                from ..private_opponent_library_cast_model import uses_damage_library_cast_selection
                from .damage_library_cast_order import prepare_damage_library_graveyard_order
                from .public_library_piles import prepare_public_pile_graveyard_order

                if intent.committed_graveyard_treasure:
                    from .revealed_legendary_graveyard_treasure import prepare_legendary_treasure_graveyard_order

                    prepare_order = prepare_legendary_treasure_graveyard_order
                else:
                    prepare_order = (prepare_damage_library_graveyard_order if uses_damage_library_cast_selection(continuation.effect)
                                     else prepare_public_pile_graveyard_order)
            elif "_committed_token_sweep" in continuation.effect:
                from .token_sweep import prepare_token_sweep_order

                prepare_order = prepare_token_sweep_order
            elif "linked_landfall_settlement" in continuation.effect:
                from .linked_landfall_settlement import prepare_linked_settlement_order
                prepare_order = prepare_linked_settlement_order
            else:
                from .discard_graveyard_order import prepare_discard_graveyard_order

                prepare_order = prepare_discard_graveyard_order

            owner, waiting_order = prepare_order(
                host, continuation, intent, required, index=index, count=len(intents),
            )
            _finish_preparation(
                host, continuation=replace(continuation, effect=waiting_order.continuation_effect),
                actor=owner, preparation=waiting_order, committed_results={},
            )
            return False
        except ReplacementChoiceRequired as required:
            if index == 0 and apnap_order is not None:
                raise SemanticChoiceError("APNAP replacement inputs changed after physical ordering") from required
            semantic_intent_identity(intent)
            _issue_preparation_replacement_choice(
                host,
                continuation=continuation,
                actor=actor,
                intent=intent,
                intent_index=index,
                required=required,
            )
            return False
        expected = None
        replacement_selections = ()
    _finish_preparation(
        host,
        continuation=continuation,
        actor=actor,
        preparation=preparation,
        committed_results=committed_results,
    )
    return True


def _reprepare_saved_choice(host, item, actor, handler, effect):
    if effect.get("op") != "fixed_library_selection" or effect.get("schema_version") != 3:
        return handler.prepare(effect, host._semantic_choice_context(item, actor, effect))
    choice_fields = {
        "_choice_actor", "_effective_maximum", "_effective_minimum",
        "_eligible_groups", "_looked_objects", "_stack_label",
    }
    instruction = {key: value for key, value in effect.items() if key not in choice_fields}
    prepared = handler.prepare(instruction, host._semantic_choice_context(item, actor, instruction))
    if prepared.continuation_effect != effect:
        raise SemanticChoiceError("Battlefield library selection changed its saved choice frame")
    return prepared


def resume_semantic_preparation(
    host: SemanticPreparationCoordinationHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    try:
        raw_continuation = restored.thaw_semantic_choice_continuation()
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
                "Semantic preparation stack object no longer exists"
            )
        host._validate_semantic_frame(
            continuation.semantic_frame.to_dict(), item
        )
        actor = restored.semantic_choice_actor
        from .engine_coordination import require_saved_trigger_choice

        require_saved_trigger_choice(host, item, continuation, actor, registry=registry, handler=handler)
        preparation = _reprepare_saved_choice(host, item, actor, handler, continuation.effect)
        continue_semantic_preparation(
            host,
            continuation=continuation,
            actor=actor,
            preparation=preparation,
            start_index=restored.intent_index,
            replacement_selections=(
                *restored.replacement_selections,
                selection,
            ),
            expected_intent_kind=restored.semantic_intent_kind,
            expected_intent=expected_intent,
        )
    except (SemanticChoiceError, ReplacementEffectError) as exc:
        raise error_type(str(exc)) from exc
