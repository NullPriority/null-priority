"""Resolve the announced pair after ordinary trigger placement and target revalidation."""

from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.domain_intent import DomainEffectIntent
from ..text_box_exchange_model import (
    DEPENDENCIES, OPERATION, TextBoxExchangeIntent, validate_instruction,
)
from .model import SemanticChoiceError, automatic_preparation


def _announced_identity(stack, ref):
    snapshot = stack.target_snapshots.get(ref)
    if (not snapshot or type(snapshot.get("object_id")) is not str
            or type(snapshot.get("zone_change_counter")) is not int
            or snapshot["zone_change_counter"] < 0):
        raise SemanticChoiceError("Text exchange lost an announced target incarnation")
    oid = snapshot["object_id"]
    return ContinuousObjectIdentity(oid, f"{oid}@{snapshot['zone_change_counter']}")


def _bind_pair(effect, context):
    refs = validate_instruction(effect, resolved=True)
    stack = context.query.stack_object(context.stack_ref)
    if (stack is None or stack.kind not in {"triggered_ability", "triggered_ability_copy"}
            or stack.semantic_key != context.semantic_program_id
            or context.actor != context.stack_controller or stack.controller != context.actor
            or context.actor not in context.query.active_seats or tuple(stack.targets) != refs):
        raise SemanticChoiceError("Text exchange requires the resolving controller and announced targets")
    # A partially illegal pair still resolves, but the exchange is indivisible.
    if None in refs or context.source_object_id is None:
        return None
    source = ContinuousObjectIdentity(context.source_object_id, context.source_logical_object_id)
    recipients = tuple(_announced_identity(stack, ref) for ref in refs)
    return TextBoxExchangeIntent(context.actor, stack.ref, stack.semantic_key, source, recipients, refs)


@dataclass(frozen=True, slots=True)
class TextBoxExchangeHandler:
    operation: str = OPERATION
    handler_id: str = "choice.public.text-box-exchange.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.3d", "608.2b", "611.2c", "613.1c", "701.12h")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ()
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", "TextBoxExchangeIntent", "execute_text_box_exchange")
    replay_fixture: str = "text-box-exchange"
    test_modules: tuple[str, ...] = ("tests.test_text_box_exchange",)

    @staticmethod
    def requires_object_rows(effect):
        return False

    def prepare(self, effect, context):
        try:
            intent = _bind_pair(effect, context)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        reason = "Resolve the exchange of two announced rules text boxes"
        commits = () if intent is None else (DomainEffectIntent(
            actor=intent.actor, operation=OPERATION, effect=FrozenMap(intent.commit_payload()), reason=reason,
        ),)
        return automatic_preparation(
            reason=reason, continuation_effect=FrozenMap(effect), intents=commits,
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("The targets are selected when the trigger is placed")


HANDLERS = (TextBoxExchangeHandler(),)
