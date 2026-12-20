"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-296``
(``p2-b6-56``).

1. ``MaeveInsidiousSingerChoiceHandler`` — Selects a target creature on the
   battlefield to goad until controller's next turn and registers a delayed
   triggered ability for this turn whenever it attacks one of the controller's
   opponents.
2. ``SplitDecisionChoiceHandler`` — Selects the target instant or sorcery spell
   (if not already bound) and starts the APNAP will-of-the-council vote.
3. ``SplitDecisionVoteChoiceHandler`` — Collects each active player's vote for
   ``denial`` or ``duplication`` in APNAP order starting with the controller,
   then emits ``SplitDecisionResolveIntent``.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_56_runtime import (
    MAEVE_CAPABILITY,
    MAEVE_HANDLER_ID,
    MAEVE_NAME,
    MAEVE_OP,
    SPLIT_DECISION_CAPABILITY,
    SPLIT_DECISION_HANDLER_ID,
    SPLIT_DECISION_NAME,
    SPLIT_DECISION_OP,
    SPLIT_DECISION_OPTIONS,
    SPLIT_DECISION_VOTE_HANDLER_ID,
    SPLIT_DECISION_VOTE_OP,
    MaeveInsidiousSingerGoadIntent,
    SplitDecisionResolveIntent,
    _battlefield_creature_refs,
    _current_turn_sequence,
    _legal_instant_or_sorcery_stack_refs,
    _voting_order,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "vote", "outcome"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single ref response for '{field_name}', got {type(response).__name__}"
    )


class MaeveInsidiousSingerChoiceHandler:
    handler_id: str = MAEVE_HANDLER_ID
    operation: str = MAEVE_OP
    capability: str = MAEVE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 508.1d", "CR 603.7", "CR 701.15")
    capability_dependencies: tuple[str, ...] = (MAEVE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        legal_refs = _battlefield_creature_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="No legal target creature on the battlefield to goad."
                ),
                continuation_effect=FrozenMap({}),
            )

        bound_target = effect.get("target_ref")
        if isinstance(bound_target, str) and bound_target in legal_refs:
            intent = MaeveInsidiousSingerGoadIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=bound_target,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"Target creature {bound_target} already bound for {MAEVE_NAME}."
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MAEVE_NAME}: Choose target creature to goad.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAEVE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "turn_sequence": turn_seq,
                    "legal_refs": tuple(legal_refs),
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(host_or_query)

        legal_refs = _battlefield_creature_refs(host_or_query)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal goad target '{target_ref}'; legal creatures: {legal_refs}"
            )
        intent = MaeveInsidiousSingerGoadIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class SplitDecisionChoiceHandler:
    handler_id: str = SPLIT_DECISION_HANDLER_ID
    operation: str = SPLIT_DECISION_OP
    capability: str = SPLIT_DECISION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 115.1", "CR 701.12", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (SPLIT_DECISION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        legal_refs = _legal_instant_or_sorcery_stack_refs(
            host_or_query,
            exclude_ref=source_ref,
        )
        bound_target = effect.get("target_ref")
        if isinstance(bound_target, str) and bound_target in legal_refs:
            # Target already bound; go straight to the first voter's vote choice.
            return SplitDecisionVoteChoiceHandler().prepare(
                host_or_query,
                item,
                {
                    "op": SPLIT_DECISION_VOTE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": bound_target,
                    "order": order,
                    "votes": (),
                },
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="No legal instant or sorcery spell on the stack."
                ),
                continuation_effect=FrozenMap({}),
            )

        request = SemanticChoiceRequest(
            prompt=f"{SPLIT_DECISION_NAME}: Choose target instant or sorcery spell.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("stack",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "order": order,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SPLIT_DECISION_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "order": order,
                    "legal_refs": legal_refs,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        legal_refs = _legal_instant_or_sorcery_stack_refs(
            host_or_query,
            exclude_ref=source_ref,
        )
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Split Decision target '{target_ref}'; legal spells: {legal_refs}"
            )
        next_effect = FrozenMap(
            {
                "op": SPLIT_DECISION_VOTE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
                "order": order,
                "votes": (),
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


class SplitDecisionVoteChoiceHandler:
    handler_id: str = SPLIT_DECISION_VOTE_HANDLER_ID
    operation: str = SPLIT_DECISION_VOTE_OP
    capability: str = SPLIT_DECISION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.4", "CR 701.12", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (SPLIT_DECISION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        raw_votes = effect.get("votes") or ()
        votes = tuple((str(v[0]), str(v[1])) for v in raw_votes)
        voted_seats = {seat for seat, _ in votes}
        next_voter = next((seat for seat in order if seat not in voted_seats), None)

        if next_voter is None:
            intent = SplitDecisionResolveIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                order=order,
                votes=votes,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="All players have voted."),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=f"{SPLIT_DECISION_NAME} (Will of the council): {next_voter}, vote for denial or duplication on {target_ref}.",
            choice=ScalarChoice(
                field_name="vote",
                legal_values=SPLIT_DECISION_OPTIONS,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "voter": next_voter,
                    "order": order,
                    "votes": tuple(FrozenMap({"player": s, "vote": v}) for s, v in votes),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SPLIT_DECISION_VOTE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "order": order,
                    "votes": votes,
                    "voter": next_voter,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        raw_order = effect.get("order")
        order = (
            tuple(str(s) for s in raw_order)
            if isinstance(raw_order, (list, tuple)) and raw_order
            else _voting_order(host_or_query, controller)
        )
        raw_votes = effect.get("votes") or ()
        votes = tuple((str(v[0]), str(v[1])) for v in raw_votes)
        voted_seats = {seat for seat, _ in votes}
        voter = str(
            effect.get("voter")
            or next((seat for seat in order if seat not in voted_seats), controller)
        )

        vote = _extract_scalar(response, "vote")
        if vote not in SPLIT_DECISION_OPTIONS:
            raise SemanticChoiceError(
                f"Invalid vote '{vote}'; expected one of {SPLIT_DECISION_OPTIONS}"
            )
        updated_votes = (*votes, (voter, vote))
        updated_voted = {seat for seat, _ in updated_votes}
        remaining = next((seat for seat in order if seat not in updated_voted), None)

        if remaining is not None:
            next_effect = FrozenMap(
                {
                    "op": SPLIT_DECISION_VOTE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "order": order,
                    "votes": updated_votes,
                    "voter": remaining,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        new_targets: tuple[str, ...] = ()
        if isinstance(response, Mapping):
            raw_nt = response.get("new_targets")
            if isinstance(raw_nt, (list, tuple)) and all(isinstance(t, str) for t in raw_nt):
                new_targets = tuple(raw_nt)

        intent = SplitDecisionResolveIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            order=order,
            votes=updated_votes,
            new_targets=new_targets,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_56_CHOICE_HANDLERS: tuple[Any, ...] = (
    MaeveInsidiousSingerChoiceHandler(),
    SplitDecisionChoiceHandler(),
    SplitDecisionVoteChoiceHandler(),
)
