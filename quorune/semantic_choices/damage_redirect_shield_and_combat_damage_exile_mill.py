"""Semantic choice handlers for Divine Deflection (choose any target at cast
time for the prevented damage shield) and Gloom Surgeon (mandatory combat
damage prevention and library-top exile replacement).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_redirect_shield_and_combat_damage_exile_mill import (
    DIVINE_DEFLECTION_CAPABILITY,
    DIVINE_DEFLECTION_HANDLER_ID,
    DIVINE_DEFLECTION_NAME,
    DIVINE_DEFLECTION_OP,
    DivineDeflectionIntent,
    GLOOM_SURGEON_CAPABILITY,
    GLOOM_SURGEON_HANDLER_ID,
    GLOOM_SURGEON_OP,
    GloomSurgeonIntent,
    classify_target_kind,
    legal_any_target_refs,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


def _as_nonneg_int(val: Any, default: int = 0) -> int:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return default


def _as_optional_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Divine Deflection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DivineDeflectionChoiceHandler:
    handler_id: str = DIVINE_DEFLECTION_HANDLER_ID
    operation: str = DIVINE_DEFLECTION_OP
    capability: str = DIVINE_DEFLECTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.1",
        "CR 120.3",
        "CR 608.2b",
        "CR 615.1",
        "CR 615.5",
        "CR 615.7",
        "CR 615.12",
    )
    capability_dependencies: tuple[str, ...] = (DIVINE_DEFLECTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        x_value = _as_nonneg_int(effect.get("x_value"), 0)
        turn_seq = _as_optional_int(effect.get("turn_sequence"))
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        target_ref = str(effect.get("target_ref") or "")
        target_kind = str(effect.get("target_kind") or "")

        if not had_target or target_illegal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="divine_deflection_illegal_target"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DivineDeflectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_ref=target_ref,
                        target_kind=target_kind,
                        turn_sequence=turn_seq,
                        had_target=had_target,
                        target_illegal=True,
                    ),
                ),
            )

        if target_ref:
            resolved_kind = target_kind or classify_target_kind(
                host_or_query, target_ref
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="divine_deflection_target_bound"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DivineDeflectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_ref=target_ref,
                        target_kind=resolved_kind,
                        turn_sequence=turn_seq,
                        had_target=True,
                        target_illegal=False,
                    ),
                ),
            )

        legal_targets = legal_any_target_refs(host_or_query, controller)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="divine_deflection_no_legal_target"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DivineDeflectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_ref="",
                        target_kind="",
                        turn_sequence=turn_seq,
                        had_target=False,
                        target_illegal=True,
                    ),
                ),
            )

        continuation = {
            "op": DIVINE_DEFLECTION_OP,
            "controller": controller,
            "source_ref": source_ref,
            "x_value": x_value,
            "turn_sequence": turn_seq,
            "legal_targets": legal_targets,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{DIVINE_DEFLECTION_NAME}: Choose any target for the "
                "prevented damage."
            ),
            choice=ScalarChoice(
                field_name="target_ref",
                legal_values=legal_targets,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        x_value = _as_nonneg_int(continuation_effect.get("x_value"), 0)
        turn_seq = _as_optional_int(continuation_effect.get("turn_sequence"))
        legal_targets = tuple(
            str(v) for v in (continuation_effect.get("legal_targets") or ())
        )

        chosen = _extract_str(response, "target_ref", "value", "choice")
        if not chosen or (legal_targets and chosen not in legal_targets):
            raise SemanticChoiceError(
                f"Illegal target {chosen!r} for {DIVINE_DEFLECTION_NAME}; "
                f"expected one of {legal_targets!r}"
            )
        target_kind = classify_target_kind(host_or_query, chosen)
        return SemanticChoiceCompletion(
            intents=(
                DivineDeflectionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_value,
                    target_ref=chosen,
                    target_kind=target_kind,
                    turn_sequence=turn_seq,
                    had_target=True,
                    target_illegal=False,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Gloom Surgeon
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GloomSurgeonChoiceHandler:
    handler_id: str = GLOOM_SURGEON_HANDLER_ID
    operation: str = GLOOM_SURGEON_OP
    capability: str = GLOOM_SURGEON_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 510.1",
        "CR 510.2",
        "CR 614.1",
        "CR 615.1",
        "CR 615.12",
    )
    capability_dependencies: tuple[str, ...] = (GLOOM_SURGEON_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        damage_amount = _as_nonneg_int(effect.get("damage_amount"), 0)
        damage_source_ref = str(effect.get("damage_source_ref") or "")
        is_combat = bool(effect.get("is_combat", True))
        damage_cant_be_prevented = bool(
            effect.get("damage_cant_be_prevented", False)
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="gloom_surgeon_mandatory_replacement"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                GloomSurgeonIntent(
                    controller=controller,
                    source_ref=source_ref,
                    damage_amount=damage_amount,
                    damage_source_ref=damage_source_ref,
                    is_combat=is_combat,
                    damage_cant_be_prevented=damage_cant_be_prevented,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                GloomSurgeonIntent(
                    controller=controller,
                    source_ref=source_ref,
                    damage_amount=_as_nonneg_int(
                        continuation_effect.get("damage_amount"), 0
                    ),
                    damage_source_ref=str(
                        continuation_effect.get("damage_source_ref") or ""
                    ),
                    is_combat=bool(
                        continuation_effect.get("is_combat", True)
                    ),
                    damage_cant_be_prevented=bool(
                        continuation_effect.get(
                            "damage_cant_be_prevented", False
                        )
                    ),
                ),
            ),
        )


DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS: tuple[
    Any, ...
] = (
    DivineDeflectionChoiceHandler(),
    GloomSurgeonChoiceHandler(),
)


def register_damage_redirect_shield_and_combat_damage_exile_mill_choices(
    registry: Any,
) -> None:
    """Register Divine Deflection and Gloom Surgeon choice handlers."""
    for handler in DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_CHOICE_HANDLERS",
    "DivineDeflectionChoiceHandler",
    "GloomSurgeonChoiceHandler",
    "register_damage_redirect_shield_and_combat_damage_exile_mill_choices",
)
