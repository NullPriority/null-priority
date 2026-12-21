"""Semantic choice handlers for Invigorate (alternative cost opponent & target creature)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..semantic_runtime.invigorate_alt_cost import (
    INVIGORATE_ALT_COST_CAPABILITY,
    INVIGORATE_ALT_COST_HANDLER_ID,
    INVIGORATE_ALT_COST_LIFE_GAIN,
    INVIGORATE_ALT_COST_OP,
    INVIGORATE_NAME,
    INVIGORATE_PUMP_CAPABILITY,
    INVIGORATE_PUMP_OP,
    INVIGORATE_TARGET_HANDLER_ID,
    controls_forest,
    legal_invigorate_alt_cost_opponents,
    legal_invigorate_creature_targets,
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


class InvigorateAltCostOpponentChoiceHandler:
    """Choose an opponent to gain 3 life for Invigorate's alternative cost (CR 118.9, 119.4)."""

    handler_id = INVIGORATE_ALT_COST_HANDLER_ID
    operation = INVIGORATE_ALT_COST_OP
    schema_version = 1
    rule_references = ("118.9", "118.9c", "119.4", "119.7", "202.3")
    capability_dependencies = (INVIGORATE_ALT_COST_CAPABILITY,)
    continuation_fields = ("source_ref", "controller", "legal_opponents")
    private_data = ()
    projected_fields = ("use_alternative_cost", "opponent_seat")
    mutation_path = ("quorune.semantic_runtime.invigorate_alt_cost",)
    replay_fixture = "tests/test_invigorate.py"
    test_modules = ("tests.test_invigorate",)

    def prepare(self, context: Any, payload: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(payload.get("controller") or "")
        if not controller:
            raise SemanticChoiceError(f"{INVIGORATE_NAME} alt-cost choice requires controller")
        source_ref = str(payload.get("source_ref") or "")
        has_forest = controls_forest(context, controller)
        legal_opponents = (
            legal_invigorate_alt_cost_opponents(context, controller) if has_forest else ()
        )
        preselected = str(payload.get("opponent_seat") or "")
        if preselected:
            if not has_forest:
                raise SemanticChoiceError(
                    f"{INVIGORATE_NAME} alternative cost requires controlling a Forest"
                )
            if preselected not in legal_opponents:
                raise SemanticChoiceError(
                    f"Illegal opponent {preselected!r} for {INVIGORATE_NAME} alternative cost"
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": source_ref,
                        "controller": controller,
                        "legal_opponents": tuple(legal_opponents),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="alt_cost_opponent_already_selected",
                    prepend_effects=(
                        {
                            "use_alternative_cost": True,
                            "opponent_seat": preselected,
                            "life_gain": INVIGORATE_ALT_COST_LIFE_GAIN,
                        },
                    ),
                ),
            )
        if not has_forest:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": source_ref,
                        "controller": controller,
                        "legal_opponents": (),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="no_forest_controlled",
                    prepend_effects=(
                        {
                            "use_alternative_cost": False,
                            "opponent_seat": "",
                        },
                    ),
                ),
            )
        if not legal_opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": source_ref,
                        "controller": controller,
                        "legal_opponents": (),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="no_opponent_can_gain_life",
                    prepend_effects=(
                        {
                            "use_alternative_cost": False,
                            "opponent_seat": "",
                        },
                    ),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{INVIGORATE_NAME}: choose an opponent to gain "
                    f"{INVIGORATE_ALT_COST_LIFE_GAIN} life for alternative cost."
                ),
                choice=ScalarChoice(
                    field_name="opponent_seat",
                    legal_values=tuple(legal_opponents),
                    nonempty=True,
                ),
                public_context={
                    "handler_id": self.handler_id,
                    "actor": controller,
                    "operation": self.operation,
                    "source_ref": source_ref,
                    "legal_opponents": list(legal_opponents),
                },
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "source_ref": source_ref,
                    "controller": controller,
                    "legal_opponents": tuple(legal_opponents),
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
        opponent_seat = _extract_str(response, "opponent_seat")
        legal_opponents: tuple[str, ...] = ()
        if isinstance(continuation, SemanticChoiceContinuation):
            raw_legal = continuation.continuation_effect.get("legal_opponents")
            if raw_legal:
                legal_opponents = tuple(str(s) for s in raw_legal)
        elif isinstance(continuation, SemanticChoiceRequest):
            raw_legal = continuation.public_context.get("legal_opponents")
            if raw_legal:
                legal_opponents = tuple(str(s) for s in raw_legal)
        if legal_opponents and opponent_seat not in legal_opponents:
            raise SemanticChoiceError(
                f"Illegal opponent {opponent_seat!r} for {INVIGORATE_NAME} alternative cost; "
                f"legal opponents: {legal_opponents!r}"
            )
        return SemanticChoiceCompletion(
            prepend_effects=(
                {
                    "use_alternative_cost": True,
                    "opponent_seat": opponent_seat,
                    "life_gain": INVIGORATE_ALT_COST_LIFE_GAIN,
                },
            )
        )


class InvigorateTargetCreatureChoiceHandler:
    """Choose a target creature for Invigorate's +4/+4 until end of turn (CR 115.1a, 608.2b)."""

    handler_id = INVIGORATE_TARGET_HANDLER_ID
    operation = INVIGORATE_PUMP_OP
    schema_version = 1
    rule_references = ("115.1a", "608.2b", "611.2a", "613.4c")
    capability_dependencies = (
        "target.revalidate_resolution",
        INVIGORATE_PUMP_CAPABILITY,
    )
    continuation_fields = ("source_ref", "controller", "legal_targets")
    private_data = ()
    projected_fields = ("target_ref",)
    mutation_path = ("quorune.semantic_runtime.invigorate_alt_cost",)
    replay_fixture = "tests/test_invigorate.py"
    test_modules = ("tests.test_invigorate",)

    def prepare(self, context: Any, payload: Mapping[str, Any]) -> SemanticChoicePreparation:
        controller = str(payload.get("controller") or "")
        if not controller:
            raise SemanticChoiceError(f"{INVIGORATE_NAME} target choice requires controller")
        source_ref = str(payload.get("source_ref") or "")
        legal_targets = legal_invigorate_creature_targets(context, controller)
        preselected = str(payload.get("target_ref") or "")
        if preselected:
            if preselected not in legal_targets:
                raise SemanticChoiceError(
                    f"Illegal creature target {preselected!r} for {INVIGORATE_NAME}"
                )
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
                    prepend_effects=({"target_ref": preselected},),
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
                    prepend_effects=({"target_ref": ""},),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{INVIGORATE_NAME}: choose target creature to get +4/+4 until end of turn.",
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
                f"Illegal creature target {target_ref!r} for {INVIGORATE_NAME}; "
                f"legal targets: {legal_targets!r}"
            )
        return SemanticChoiceCompletion(prepend_effects=({"target_ref": target_ref},))


INVIGORATE_CHOICE_HANDLERS = (
    InvigorateAltCostOpponentChoiceHandler(),
    InvigorateTargetCreatureChoiceHandler(),
)
