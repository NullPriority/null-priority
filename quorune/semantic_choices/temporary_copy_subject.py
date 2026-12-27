"""Offer the resolving controller one public, untargeted creature model."""

from dataclasses import dataclass
from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..rules.temporary_copy_subject import (
    REVEALED_TOP_COPY_OPERATION, REVEALED_TOP_COPY_DEPENDENCIES, revealed_top_copy_commit,
    TEMPORARY_COPY_SUBJECT_OPERATION, TEMPORARY_COPY_SUBJECT_RULES,
    TemporaryCopySubjectScope, copy_subject_commit_effect, copy_subject_object_reference,
    decode_temporary_copy_subject_effect,
)
from .model import (
    ObjectChoice, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
)
from .model import automatic_preparation, requested_preparation


def _retained_receivers(query, refs, actor, scope):
    receivers = []
    for ref in refs:
        row = query.object(ref, zones=("battlefield",))
        if (row is None or row.phased_out or "creature" not in row.types
                or scope.multiple_receivers and row.controller != actor):
            raise SemanticChoiceError("A declared copy receiver is no longer eligible")
        receivers.append(copy_subject_object_reference(row))
    return tuple(receivers)


@dataclass(frozen=True, slots=True)
class TemporaryCopySubjectChoiceHandler:
    operation: str = TEMPORARY_COPY_SUBJECT_OPERATION
    handler_id: str = "choice.copy.temporary-public-subject.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = TEMPORARY_COPY_SUBJECT_RULES
    capability_dependencies: tuple[str, ...] = ("target.revalidate_resolution",)
    continuation_fields: tuple[str, ...] = ("scope", "actor", "receivers", "offered")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SemanticChoiceCompletion.prepend_effects", "copy_until_end_of_turn")
    replay_fixture: str = "temporary-public-copy-subject"
    test_modules: tuple[str, ...] = ("tests.test_temporary_copy_subject",)

    def prepare(self, effect, context):
        from ..rules.linked_clue_copy import has_linked_clue_copy_version
        if has_linked_clue_copy_version(effect):
            from .linked_clue_copy import prepare_linked_clue_copy

            return prepare_linked_clue_copy(effect, context)
        try:
            actor = context.actor
            if actor != context.stack_controller:
                raise ValueError("Temporary copy choice requires its original resolving controller")
            scope = decode_temporary_copy_subject_effect(effect, actor=actor)
            receivers = _retained_receivers(context.query, effect["receivers"], actor, scope)
            rows = sorted(context.query.objects(zones=("battlefield",)), key=lambda row: row.ref)
            offered = {row.ref: copy_subject_object_reference(row) for row in rows if scope.accepts_subject(row)}
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        saved = FrozenMap({"op": self.operation, "scope": scope.value, "actor": actor,
                           "receivers": receivers, "offered": offered})
        if not offered:
            return automatic_preparation(
                continuation_effect=saved,
                reason="No eligible creature can supply the copy",
            )
        prompt = ("Choose a creature on the battlefield to copy." if scope.multiple_receivers
                  else "Choose a nonlegendary creature on the battlefield to copy.")
        return requested_preparation(
            prompt=prompt,
            choice=ObjectChoice(field_name="card", legal_refs=tuple(offered), zones=("battlefield",)),
            public_context=FrozenMap({"operation": self.operation, "stack": context.stack_ref}),
            continuation_effect=saved,
        )

    def complete(self, continuation, response, query):
        from ..rules.linked_clue_copy import has_linked_clue_copy_version
        effect = continuation.effect
        if has_linked_clue_copy_version(effect):
            from .linked_clue_copy import complete_linked_clue_copy

            return complete_linked_clue_copy(continuation, response, query)
        if (set(effect) != {"op", "scope", "actor", "receivers", "offered"} or effect["op"] != self.operation
                or effect["actor"] != continuation.semantic_frame.controller
                or not isinstance(effect["offered"], Mapping) or not isinstance(effect["receivers"], tuple)):
            raise SemanticChoiceError("Temporary copy subject lost its original choice and targets")
        if set(response) - {"card", "action", "action_id", "choice_schema", "reason"}:
            raise SemanticChoiceError("Temporary copy subject accepts one offered creature reference")
        try:
            scope = TemporaryCopySubjectScope(effect["scope"])
            ref = response.get("card")
            if type(ref) is not str or ref not in effect["offered"]:
                raise ValueError("Choose an offered copy subject")
            current = query.object(ref, zones=("battlefield",))
            if not scope.accepts_subject(current) or effect["offered"][ref] != FrozenMap(copy_subject_object_reference(current)):
                raise ValueError("The chosen copy subject changed before completion")
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return SemanticChoiceCompletion(prepend_effects=(
            FrozenMap(copy_subject_commit_effect(scope, effect["offered"][ref], effect["receivers"])),
        ))


def _reveal_checkpoint(query, stack, actor, program, version):
    from .context import round_binding, round_checkpoint

    row, signature = round_binding(query, stack, actor, program)
    origin = query.resolution_source
    if (row is None or row.kind not in {"triggered_ability", "triggered_ability_copy"}
            or row.targets or row.modes or actor not in query.active_seats
            or origin is None or not origin.object_id or not origin.logical_object_id):
        raise SemanticChoiceError("The resolving combat occurrence is unavailable")
    parent = {"player": actor, "stack": stack, "program": program,
              "receiver": {"object_id": origin.object_id, "logical_object_id": origin.logical_object_id}}
    refs = query.library_refs(actor, top_first=True)
    top = query.object(refs[0], zones=("library",)) if refs else None
    if refs and (top is None or not top.logical_object_id or top.owner != actor):
        raise SemanticChoiceError("The original library top is unavailable")
    return top, round_checkpoint({
        "op": REVEALED_TOP_COPY_OPERATION, "parent": parent, "occurrence": signature,
        "top": copy_subject_object_reference(top) if top else None,
    }, (program, version))


@dataclass(frozen=True, slots=True)
class RevealedTopCopyChoiceHandler:
    operation: str = REVEALED_TOP_COPY_OPERATION
    handler_id: str = "choice.copy.revealed-library-top.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("113.7a", "400.7", "514.2", "603.2", "608.2d", "707.2", "707.9")
    capability_dependencies: tuple[str, ...] = REVEALED_TOP_COPY_DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("parent", "top", "occurrence", "_checkpoint_version", "_digest")
    private_data: tuple[str, ...] = ("top", "occurrence", "_digest")
    projected_fields: tuple[str, ...] = ("prompt", "operation", "stack")
    mutation_path: tuple[str, ...] = ("RevealLibraryCardsIntent", "copy_until_end_of_turn")
    replay_fixture: str = "revealed-library-top-copy"
    test_modules: tuple[str, ...] = ("tests.test_temporary_copy_subject", "tests.test_temporary_self_copy")

    def prepare(self, effect, context):
        top, saved = _reveal_checkpoint(
            context.query, context.stack_ref, context.actor, context.semantic_program_id, context.semantic_program_version,
        )
        if (context.actor != context.stack_controller
                or FrozenMap(effect) != FrozenMap({"op": self.operation, **saved["parent"]})):
            raise SemanticChoiceError("The reveal requires its original trigger and library")
        if top is None:
            return automatic_preparation(continuation_effect=saved, reason="The library is empty")
        return requested_preparation(
            prompt="Reveal the top card of your library?",
            choice=ScalarChoice("choice", ("reveal", "decline")),
            public_context=FrozenMap({"operation": self.operation, "stack": context.stack_ref}),
            continuation_effect=saved,
        )

    def complete(self, continuation, response, query):
        from .context import round_answer

        frame = continuation.semantic_frame
        top, saved = _reveal_checkpoint(
            query, frame.stack_object, frame.controller, frame.semantic_program_id, frame.semantic_program_version,
        )
        if (top is None or continuation.stack_ref != frame.stack_object or continuation.remaining
                or continuation.handler_id != self.handler_id or continuation.handler_version != self.schema_version
                or continuation.effect != saved):
            raise SemanticChoiceError("The reveal or its library top changed during the decision")
        choice = round_answer(response, ScalarChoice("choice", ("reveal", "decline")))
        if choice == "decline":
            return SemanticChoiceCompletion()
        if choice != "reveal":
            raise SemanticChoiceError("Choose whether to reveal the top card")
        return SemanticChoiceCompletion(prepend_effects=(revealed_top_copy_commit(saved["parent"], top),))
