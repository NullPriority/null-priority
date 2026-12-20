"""Semantic choice handlers for P2 Batch 3 ``p2-sb-94`` (``p2-b3-34``).

Provides ``NecronOverlordChoiceHandler`` to drive interactive selection of
X, the X untapped artifacts to tap (excluding Necron Overlord itself), and the
target opponent when activating Relentless March.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..semantic_runtime.p2_b3_34_runtime import (
    NECRON_OVERLORD_CAPABILITY,
    NECRON_OVERLORD_HANDLER_ID,
    NECRON_OVERLORD_NAME,
    NECRON_OVERLORD_OP,
    activate_necron_overlord_ability,
    legal_necron_overlord_artifact_candidates,
    legal_necron_overlord_opponents,
)
from .model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoiceRequest,
)


class NecronOverlordChoiceHandler:
    """Choice handler for activating Necron Overlord's Relentless March."""

    handler_id = NECRON_OVERLORD_HANDLER_ID
    operation = NECRON_OVERLORD_OP
    op = NECRON_OVERLORD_OP
    schema_version = 1
    rule_references = ("CR 107.3", "CR 119.3", "CR 602.2", "CR 608.2b")
    capability_dependencies = (NECRON_OVERLORD_CAPABILITY,)

    def prepare(self, host: Any, context: Mapping[str, Any]) -> SemanticChoiceRequest | AutoContinue:
        controller = str(context.get("controller") or "")
        source_id = str(context.get("source_id") or "")
        candidates = legal_necron_overlord_artifact_candidates(host, controller, source_id)
        opponents = legal_necron_overlord_opponents(host, controller)
        if not opponents:
            raise SemanticChoiceError(
                f"No legal target opponents for {NECRON_OVERLORD_NAME}."
            )
        return SemanticChoiceRequest(
            handler_id=self.handler_id,
            actor=controller,
            prompt=(
                f"Choose X, X other untapped artifacts to tap, and a target opponent "
                f"for {NECRON_OVERLORD_NAME}."
            ),
            options=tuple(c.object_id for c in candidates),
            metadata={
                "source_id": source_id,
                "controller": controller,
                "legal_artifact_ids": [c.object_id for c in candidates],
                "legal_opponents": list(opponents),
                "max_x": len(candidates),
            },
        )

    def complete(
        self,
        host: Any,
        context: Mapping[str, Any],
        choice: Mapping[str, Any],
    ) -> Any:
        controller = str(context.get("controller") or "")
        source_id = str(context.get("source_id") or "")
        x_value = int(choice.get("x_value", 0))
        artifact_ids = tuple(choice.get("artifact_ids") or ())
        target_opponent = str(choice.get("target_opponent") or "")
        pay_mana = bool(choice.get("pay_mana", True))
        check_sick = bool(choice.get("check_summoning_sickness", True))
        return activate_necron_overlord_ability(
            host,
            controller,
            source_id,
            x_value,
            artifact_ids,
            target_opponent,
            pay_mana=pay_mana,
            check_summoning_sickness=check_sick,
        )


P2_B3_34_CHOICE_HANDLERS: tuple[Any, ...] = (NecronOverlordChoiceHandler(),)
