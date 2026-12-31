"""Resolve the parity choice and hand its entire set to the shared APNAP commit."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap, immutable_fingerprint
from ..rules import creature_parity_exile as parity
from .apnap_commit import APNAP_OBJECT_COMMIT_OPERATION
from .model import ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError, requested_preparation


def _snapshot(query, actor, stack_ref, program_key):
    source = query.resolution_source
    item = query.stack_object(stack_ref)
    if (actor not in query.active_seats or source is None or source.stack_ref != stack_ref
            or item is None or item.controller != actor or item.semantic_key != program_key
            or item.kind not in {"spell", "spell_copy"} or item.targets or item.modes):
        raise SemanticChoiceError("The resolving untargeted spell or its controller changed")
    try:
        return parity.creature_snapshot(query, actor)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class CreatureParityExileHandler:
    operation: str = parity.OPERATION
    handler_id: str = "choice.exile.creature-mana-parity.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "202.3", "406.2", "608.2c", "608.2d")
    capability_dependencies: tuple[str, ...] = parity.DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "creatures")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("stack", "operation")
    mutation_path: tuple[str, ...] = ("choice.apnap.object-commit.v1",)
    replay_fixture: str = "creature-mana-parity-exile"
    test_modules: tuple[str, ...] = ("tests.test_chosen_creature_type_destruction",)

    def prepare(self, effect, context):
        if context.actor != context.stack_controller:
            raise SemanticChoiceError("Only the resolving controller chooses mana value parity")
        try:
            parity.validate_instruction(effect, context.actor)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        rows = _snapshot(context.query, context.actor, context.stack_ref, context.semantic_program_id)
        return requested_preparation(
            prompt="Choose odd or even. Exile each creature with that mana value parity.",
            choice=ScalarChoice("choice", parity.CHOICES),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation}),
            continuation_effect=FrozenMap({**effect, "creatures": rows}),
        )

    def complete(self, continuation, response, query):
        frame = continuation.semantic_frame
        actor = frame.controller
        rows = _snapshot(query, actor, continuation.stack_ref, frame.semantic_program_id)
        expected = FrozenMap({**parity.instruction(actor), "creatures": rows})
        if immutable_fingerprint(continuation.effect) != immutable_fingerprint(expected):
            raise SemanticChoiceError("Stale creature or changed mana value in the exile choice")
        choice = response.get("choice")
        if set(response) - {"action", "choice_schema", "label", "choice"}:
            raise SemanticChoiceError("A parity decision accepts only the issued choice")
        try:
            refs = parity.matching_refs(rows, choice)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        # One movement instruction, including composed permanents. Never dispatch
        # one move per creature or advance priority between choice and movement.
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            "op": APNAP_OBJECT_COMMIT_OPERATION, "actor": actor, "object_refs": refs,
            "expected_zones": ("battlefield",), "destination": "exile",
            "reason": "Exile creatures by mana value parity", "event_code": "choice.exile",
            "message": f"{actor} chose {choice} and exiled the matching creatures.",
        }),))
