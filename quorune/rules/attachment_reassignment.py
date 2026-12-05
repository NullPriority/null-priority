"""Native rules owner for ordered optional controlled attachment reassignment."""

from dataclasses import dataclass

from _quorune_rules_native import AttachmentReassignment
from ..semantic_choices.model import SemanticChoiceError

OPERATION = "choose_optional_attachment_reassignment"
MECHANIC = "optional-per-attachment-controlled-creature"
CAPABILITY = "attachment.action.per_attachment_controlled_creature"
COMMIT_FIELD = "optional_attachment_reassignment_commit"


def attachment_reassignment_template(body):
    return AttachmentReassignment.compile(body)


def attachment_reassignment_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return AttachmentReassignment.node(effects, target_schema, mechanic_ids)


def attachment_reassignment_runtime_dependencies(program):
    return AttachmentReassignment.runtime(program)


def is_closed_attachment_reassignment_program(program):
    try:
        required = attachment_reassignment_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def attachment_reassignment_snapshot(host, actor, item):
    return AttachmentReassignment.snapshot(host, actor, item)


def commit_attachment_reassignment(host, effect, *, actor, reason):
    from ..errors import GameRuleError

    try:
        return AttachmentReassignment.commit(host, effect, actor, reason)
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class AttachmentReassignmentHandler:
    operation: str = OPERATION
    handler_id: str = "choice.attachment.optional-per-controlled-attachment.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.10", "CR 301.5", "CR 303.4", "CR 608.2c", "CR 701.3")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("phase", "cohort", "remaining", "assignments", "destinations")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "attachment", "objects")
    mutation_path: tuple[str, ...] = ("attach", "commit_object_attachment_moves")
    replay_fixture: str = "optional-controlled-attachment-reassignment"
    test_modules: tuple[str, ...] = ("tests.test_batch_b_attachment_reassignment",)

    def prepare(self, effect, context):
        try:
            return AttachmentReassignment.prepare(effect, context)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete(self, continuation, response, query):
        try:
            return AttachmentReassignment.complete(continuation, response, query)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
