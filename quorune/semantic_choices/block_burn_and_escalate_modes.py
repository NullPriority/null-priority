"""Semantic choice handlers for Blessed Alliance (Escalate modal choices)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..semantic_runtime.block_burn_and_escalate_modes import (
    BLESSED_ALLIANCE_CAPABILITY,
    BLESSED_ALLIANCE_HANDLER_ID,
    BLESSED_ALLIANCE_MAX_UNTAP_TARGETS,
    BLESSED_ALLIANCE_MODES,
    BLESSED_ALLIANCE_MODE_GAIN_LIFE,
    BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER,
    BLESSED_ALLIANCE_MODE_UNTAP_CREATURES,
    BLESSED_ALLIANCE_NAME,
    BLESSED_ALLIANCE_OP,
    BLESSED_ALLIANCE_SACRIFICE_HANDLER_ID,
    BLESSED_ALLIANCE_SACRIFICE_OP,
    attacking_creatures_controlled_by,
    validate_blessed_alliance_modes,
)
from .model import (
    AutoContinue,
    FrozenMap,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_selected_refs_895a3c83 as _extract_selected_refs,
    shared_extract_str_01e289f5 as _extract_str,
)


class BlessedAllianceModesChoiceHandler:
    """Choose 1-3 distinct modes for Blessed Alliance at cast time (CR 702.120)."""

    handler_id = BLESSED_ALLIANCE_HANDLER_ID
    operation = BLESSED_ALLIANCE_OP
    schema_version = 1
    rule_references = ("608.2b", "701.17", "701.21", "702.120")
    capability_dependencies = (
        "casting.escalate.fixed_mana",
        "life.change.effect",
        "permanent.untap.effect",
        "target.revalidate_resolution",
        BLESSED_ALLIANCE_CAPABILITY,
    )
    continuation_fields = ("source_ref", "controller", "modes")
    private_data = ()
    projected_fields = ("modes", "target_player", "untap_target_refs", "target_opponent")
    mutation_path = ("quorune.semantic_runtime.block_burn_and_escalate_modes",)
    replay_fixture = "tests/test_block_burn_and_escalate_modes.py"
    test_modules = ("tests.test_block_burn_and_escalate_modes",)

    def prepare(self, context: Any, payload: Mapping[str, Any]) -> SemanticChoicePreparation:
        del context
        controller = str(payload.get("controller") or "")
        if not controller:
            raise SemanticChoiceError(f"{BLESSED_ALLIANCE_NAME} modes choice requires controller")
        raw_modes = payload.get("modes")
        if raw_modes:
            selected = validate_blessed_alliance_modes(raw_modes)
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": str(payload.get("source_ref") or ""),
                        "controller": controller,
                        "modes": list(selected),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="modes_already_selected",
                    prepend_effects=({"modes": list(selected)},),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{BLESSED_ALLIANCE_NAME}: choose one or more modes (Escalate {{2}} per extra mode).",
                choice=ScalarChoice(
                    field_name="modes",
                    legal_values=tuple(BLESSED_ALLIANCE_MODES),
                    nonempty=True,
                ),
                public_context={
                    "handler_id": self.handler_id,
                    "actor": controller,
                    "operation": self.operation,
                    "source_ref": str(payload.get("source_ref") or ""),
                    "max_untap_targets": BLESSED_ALLIANCE_MAX_UNTAP_TARGETS,
                    "modes": list(BLESSED_ALLIANCE_MODES),
                },
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "source_ref": str(payload.get("source_ref") or ""),
                    "controller": controller,
                }
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation | SemanticChoiceRequest,
        response: Mapping[str, Any],
        query: Any = None,
    ) -> SemanticChoiceCompletion:
        del continuation, query
        if isinstance(response, Mapping) and "modes" in response:
            raw_modes = response["modes"]
        else:
            raw_modes = _extract_selected_refs(response, "modes")
        selected = validate_blessed_alliance_modes(raw_modes)
        out: dict[str, Any] = {"modes": list(selected)}
        if isinstance(response, Mapping):
            if BLESSED_ALLIANCE_MODE_GAIN_LIFE in selected and "target_player" in response:
                out["target_player"] = _extract_str(response, "target_player")
            if BLESSED_ALLIANCE_MODE_UNTAP_CREATURES in selected and "untap_target_refs" in response:
                untap = _extract_selected_refs(response, "untap_target_refs")
                if len(untap) > BLESSED_ALLIANCE_MAX_UNTAP_TARGETS:
                    raise SemanticChoiceError(
                        f"At most {BLESSED_ALLIANCE_MAX_UNTAP_TARGETS} creatures may be targeted to untap"
                    )
                if len(set(untap)) != len(untap):
                    raise SemanticChoiceError("Untap target creatures must be distinct")
                out["untap_target_refs"] = list(untap)
            if BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER in selected and "target_opponent" in response:
                out["target_opponent"] = _extract_str(response, "target_opponent")
        return SemanticChoiceCompletion(prepend_effects=(out,))


class BlessedAllianceSacrificeChoiceHandler:
    """Targeted opponent chooses which of their attacking creatures to sacrifice."""

    handler_id = BLESSED_ALLIANCE_SACRIFICE_HANDLER_ID
    operation = BLESSED_ALLIANCE_SACRIFICE_OP
    schema_version = 1
    rule_references = ("608.2b", "701.17", "702.120")
    capability_dependencies = (
        "target.revalidate_resolution",
        BLESSED_ALLIANCE_CAPABILITY,
    )
    continuation_fields = ("source_ref", "target_opponent", "legal_refs")
    private_data = ()
    projected_fields = ("sacrifice_ref",)
    mutation_path = ("quorune.semantic_runtime.block_burn_and_escalate_modes",)
    replay_fixture = "tests/test_block_burn_and_escalate_modes.py"
    test_modules = ("tests.test_block_burn_and_escalate_modes",)

    def prepare(self, context: Any, payload: Mapping[str, Any]) -> SemanticChoicePreparation:
        target_opponent = str(payload.get("target_opponent") or "")
        if not target_opponent:
            raise SemanticChoiceError(
                f"{BLESSED_ALLIANCE_NAME} sacrifice choice requires target_opponent"
            )
        legal_refs = attacking_creatures_controlled_by(context, target_opponent)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": str(payload.get("source_ref") or ""),
                        "target_opponent": target_opponent,
                        "legal_refs": (),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="no_attacking_creatures",
                    prepend_effects=({"sacrifice_ref": ""},),
                ),
            )
        if len(legal_refs) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "source_ref": str(payload.get("source_ref") or ""),
                        "target_opponent": target_opponent,
                        "legal_refs": tuple(legal_refs),
                    }
                ),
                auto_continue=AutoContinue(
                    reason="single_attacking_creature",
                    prepend_effects=({"sacrifice_ref": legal_refs[0]},),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{BLESSED_ALLIANCE_NAME}: choose an attacking creature you control to sacrifice.",
                choice=ObjectChoice(
                    field_name="sacrifice_ref",
                    legal_refs=tuple(legal_refs),
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                ),
                public_context={
                    "handler_id": self.handler_id,
                    "actor": target_opponent,
                    "operation": self.operation,
                    "source_ref": str(payload.get("source_ref") or ""),
                    "target_opponent": target_opponent,
                },
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "source_ref": str(payload.get("source_ref") or ""),
                    "target_opponent": target_opponent,
                    "legal_refs": tuple(legal_refs),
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
        selected = _extract_str(response, "sacrifice_ref", "selected_ref", "ref")
        if isinstance(continuation, SemanticChoiceRequest):
            legal_refs = continuation.choice.legal_refs
        else:
            payload = getattr(continuation, "payload", None) or getattr(continuation, "context", None) or {}
            legal_refs = tuple(payload.get("legal_refs") or ())
        if selected not in set(legal_refs):
            raise SemanticChoiceError(
                f"Selected creature {selected!r} is not a legal attacking creature to sacrifice"
            )
        return SemanticChoiceCompletion(prepend_effects=({"sacrifice_ref": selected},))


BLOCK_BURN_AND_ESCALATE_CHOICE_HANDLERS: tuple[Any, ...] = (
    BlessedAllianceModesChoiceHandler(),
    BlessedAllianceSacrificeChoiceHandler(),
)

__all__ = [
    "BLOCK_BURN_AND_ESCALATE_CHOICE_HANDLERS",
    "BlessedAllianceModesChoiceHandler",
    "BlessedAllianceSacrificeChoiceHandler",
]
