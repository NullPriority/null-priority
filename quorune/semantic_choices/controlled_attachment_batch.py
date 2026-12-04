"""Offer and seal the eligible public attachments for one resolving target."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.controlled_attachment_batch import CAPABILITY, COMMIT_FIELD, OPERATION, VERSION, decode_attachment_set_choice
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _bound_target(effect):
    try:
        return decode_attachment_set_choice(effect, resolved=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _eligible_refs(query, actor):
    offered = query.choice_candidate_refs()
    rows = {row.ref: row.logical_object_id for row in query.objects(zones=("battlefield",), controller=actor)}
    return tuple((ref, rows[ref]) for ref in offered if ref in rows)


@dataclass(frozen=True, slots=True)
class ControlledAttachmentSetChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.attachment.controlled-set-to-target.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("CR 115.1d", "CR 303.4", "CR 603.3d", "CR 608.2d", "CR 701.3")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "target", "eligible_attachments")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "target", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("attach",)
    replay_fixture: str = "controlled-attachment-set"
    test_modules: tuple[str, ...] = ("tests.test_controlled_attachment_batch",)

    def prepare(self, effect, context):
        target = _bound_target(effect)
        actor = context.actor
        if actor != context.stack_controller or actor not in context.query.active_seats:
            raise SemanticChoiceError("Only the ability's resolving controller chooses attachments")
        eligible = _eligible_refs(context.query, actor) if target is not None else ()
        if not eligible:
            return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("No controlled Aura or Equipment can attach to the target"))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose Auras and Equipment to attach in timestamp order, or choose none.",
                choice=ObjectChoice(field_name="cards", legal_refs=tuple(ref for ref, _ in eligible),
                                    zones=("battlefield",), minimum=0, maximum=len(eligible), optional=True,
                                    controller_relation="self"),
                public_context=FrozenMap({"stack": context.stack_ref, "target": target, "operation": OPERATION}),
            ),
            continuation_effect=FrozenMap({**effect, "eligible_attachments": eligible}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        offered = effect.get("eligible_attachments")
        target = _bound_target({key: value for key, value in effect.items() if key != "eligible_attachments"})
        actor = continuation.semantic_frame.controller
        stack = query.stack_object(continuation.stack_ref)
        if stack is None or stack.controller != actor or actor not in query.active_seats or stack.targets != (target,):
            raise SemanticChoiceError("The resolving attachment target or controller changed")
        live = _eligible_refs(query, actor)
        refs = response.get("cards")
        if (type(refs) not in (list, tuple) or any(type(ref) is not str for ref in refs) or len(set(refs)) != len(refs)
                or offered != live or not live or not set(refs).issubset(dict(live))):
            raise SemanticChoiceError("Choose distinct eligible controlled Auras or Equipment")
        if not refs:
            return SemanticChoiceCompletion()
        identities = dict(live)
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            "op": "attach", COMMIT_FIELD: VERSION, "stack": stack.ref, "target": target,
            "selected": tuple((ref, identities[ref]) for ref in refs),
        }),))
