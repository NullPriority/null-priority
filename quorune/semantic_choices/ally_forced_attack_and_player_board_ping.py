"""Semantic choice handler for Chandra's Fury (target player or planeswalker)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..semantic_runtime.ally_forced_attack_and_player_board_ping import (
    CHANDRAS_FURY_CAPABILITY,
    CHANDRAS_FURY_HANDLER_ID,
    CHANDRAS_FURY_NAME,
    CHANDRAS_FURY_OP,
    legal_player_and_planeswalker_targets,
    resolve_fury_target_kind,
)
from .model import (
    AutoContinue,
    FrozenMap,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


class ChandrasFuryTargetChoiceHandler:
    """Choose a target player or planeswalker for Chandra's Fury (CR 115.1a, 120.3c, 608.2b)."""

    handler_id = CHANDRAS_FURY_HANDLER_ID
    operation = CHANDRAS_FURY_OP
    schema_version = 1
    rule_references = ("115.1a", "120.3a", "120.3c", "120.4", "608.2b")
    capability_dependencies = (
        "target.revalidate_resolution",
        CHANDRAS_FURY_CAPABILITY,
    )
    continuation_fields = ("source_ref", "controller", "legal_targets")
    private_data = ()
    projected_fields = ("target_ref", "target_kind")
    mutation_path = ("quorune.semantic_runtime.ally_forced_attack_and_player_board_ping",)
    replay_fixture = "tests/test_ally_forced_attack_and_player_board_ping.py"
    test_modules = ("tests.test_ally_forced_attack_and_player_board_ping",)

    def prepare(self, context: Any, payload: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(payload.get("controller") or "")
        if not controller:
            raise SemanticChoiceError(f"{CHANDRAS_FURY_NAME} target choice requires controller")
        source_ref = str(payload.get("source_ref") or "")
        legal_targets = legal_player_and_planeswalker_targets(context, spell_controller=controller)
        preselected = str(payload.get("target_ref") or "")
        if preselected:
            if preselected not in legal_targets:
                raise SemanticChoiceError(
                    f"Illegal target {preselected!r} for {CHANDRAS_FURY_NAME}"
                )
            target_kind = str(payload.get("target_kind") or resolve_fury_target_kind(context, preselected) or "player")
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": source_ref,
                        "controller": controller,
                        "legal_targets": tuple(legal_targets),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="target_already_selected",
                    prepend_effects=({"target_ref": preselected, "target_kind": target_kind},),
                ),
            )
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": source_ref,
                        "controller": controller,
                        "legal_targets": (),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=({"target_ref": "", "target_kind": ""},),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{CHANDRAS_FURY_NAME}: choose target player or planeswalker.",
                choice=ScalarChoice(
                    field_name="target_ref",
                    legal_values=tuple(legal_targets),
                    nonempty=True,
                ),
                public_context={
                    "handler_id": self.handler_id,
                    "actor": controller,
                    "operation": self.operation,
                    "source_ref": source_ref,
                    "legal_targets": list(legal_targets),
                },
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "source_ref": source_ref,
                    "controller": controller,
                    "legal_targets": tuple(legal_targets),
                }
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation | SemanticChoiceRequest,
        response: Mapping[str, Any],
        query: Any = None,
    ) -> SemanticChoiceCompletion:
        del query
        target_ref = _extract_str(response, "target_ref")
        legal_targets: tuple[str, ...] = ()
        if isinstance(continuation, SemanticChoiceContinuation):
            raw_legal = continuation.continuation_effect.get("legal_targets")
            if raw_legal:
                legal_targets = tuple(str(t) for t in raw_legal)
        elif isinstance(continuation, SemanticChoiceRequest):
            raw_legal = continuation.public_context.get("legal_targets")
            if raw_legal:
                legal_targets = tuple(str(t) for t in raw_legal)
        if legal_targets and target_ref not in legal_targets:
            raise SemanticChoiceError(
                f"Illegal target {target_ref!r} for {CHANDRAS_FURY_NAME}; legal targets: {legal_targets!r}"
            )
        out: dict[str, Any] = {"target_ref": target_ref}
        if isinstance(response, Mapping) and response.get("target_kind"):
            out["target_kind"] = str(response["target_kind"])
        return SemanticChoiceCompletion(prepend_effects=(out,))


ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_CHOICE_HANDLERS = (
    ChandrasFuryTargetChoiceHandler(),
)
