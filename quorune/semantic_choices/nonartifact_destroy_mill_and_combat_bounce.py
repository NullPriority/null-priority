"""Semantic choice handlers for Grisly Spectacle (target nonartifact creature
destroy + controller mills equal to power) and Leyline Phantom (mandatory
combat-damage self-bounce to owner's hand).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.nonartifact_destroy_mill_and_combat_bounce import (
    GRISLY_SPECTACLE_CAPABILITY,
    GRISLY_SPECTACLE_HANDLER_ID,
    GRISLY_SPECTACLE_NAME,
    GRISLY_SPECTACLE_OP,
    GrislySpectacleIntent,
    LEYLINE_PHANTOM_CAPABILITY,
    LEYLINE_PHANTOM_HANDLER_ID,
    LEYLINE_PHANTOM_OP,
    LeylinePhantomBounceIntent,
    legal_nonartifact_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


# ---------------------------------------------------------------------------
# Grisly Spectacle
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GrislySpectacleChoiceHandler:
    handler_id: str = GRISLY_SPECTACLE_HANDLER_ID
    operation: str = GRISLY_SPECTACLE_OP
    capability: str = GRISLY_SPECTACLE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2b",
        "CR 608.2h",
        "CR 701.8",
        "CR 701.17a",
    )
    capability_dependencies: tuple[str, ...] = (GRISLY_SPECTACLE_CAPABILITY,)

    def _extract_explicit_target(self, effect: Mapping[str, Any]) -> tuple[bool, str]:
        if "target_ref" in effect:
            return True, str(effect.get("target_ref") or "")
        if "target_refs" in effect:
            raw = effect.get("target_refs") or ()
            if isinstance(raw, (list, tuple)):
                first = str(raw[0]) if raw else ""
                return True, first
            raise SemanticChoiceError(
                f"{GRISLY_SPECTACLE_NAME}: target_refs must be a sequence"
            )
        return False, ""

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_nonartifact_creature_refs(host_or_query)

        has_explicit, explicit_target = self._extract_explicit_target(effect)
        if has_explicit:
            had_target_override = (
                bool(effect["had_target"]) if "had_target" in effect else None
            )
            if had_target_override is None and explicit_target:
                if explicit_target not in legal_refs:
                    raise SemanticChoiceError(
                        f"{GRISLY_SPECTACLE_NAME}: illegal target ref {explicit_target!r} "
                        "(must be a nonartifact creature on the battlefield)"
                    )
            had_target = (
                had_target_override
                if had_target_override is not None
                else bool(explicit_target)
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="grisly_spectacle_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    GrislySpectacleIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=explicit_target,
                        had_target=had_target,
                    ),
                ),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="grisly_spectacle_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    GrislySpectacleIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        had_target=False,
                    ),
                ),
            )

        continuation = {
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{GRISLY_SPECTACLE_NAME}: Choose target nonartifact creature to destroy "
                "(its controller mills cards equal to its power)."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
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
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{GRISLY_SPECTACLE_NAME}: illegal target ref {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                GrislySpectacleIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen,
                    had_target=True,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Leyline Phantom
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LeylinePhantomChoiceHandler:
    handler_id: str = LEYLINE_PHANTOM_HANDLER_ID
    operation: str = LEYLINE_PHANTOM_OP
    capability: str = LEYLINE_PHANTOM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 510.2",
        "CR 603.2",
        "CR 603.3",
    )
    capability_dependencies: tuple[str, ...] = (LEYLINE_PHANTOM_CAPABILITY,)

    def _build_intent(
        self,
        controller: str,
        source_ref: str,
        effect: Mapping[str, Any],
    ) -> LeylinePhantomBounceIntent:
        raw_damage = effect.get("damage_amount", 0)
        try:
            damage_amount = int(raw_damage or 0)
        except (TypeError, ValueError):
            damage_amount = 0
        is_combat_damage = bool(effect.get("is_combat_damage", True))
        expected_object_id = str(effect.get("expected_object_id") or "")
        return LeylinePhantomBounceIntent(
            controller=controller,
            source_ref=source_ref,
            damage_amount=damage_amount,
            is_combat_damage=is_combat_damage,
            expected_object_id=expected_object_id,
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="leyline_phantom_combat_damage_bounce"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(self._build_intent(controller, source_ref, effect),),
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
                self._build_intent(controller, source_ref, continuation_effect),
            ),
        )


NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_CHOICE_HANDLERS: tuple[Any, ...] = (
    GrislySpectacleChoiceHandler(),
    LeylinePhantomChoiceHandler(),
)


def register_nonartifact_destroy_mill_and_combat_bounce_choices(registry: Any) -> None:
    """Register Grisly Spectacle and Leyline Phantom choice handlers."""
    for handler in NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "GrislySpectacleChoiceHandler",
    "LeylinePhantomChoiceHandler",
    "NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_CHOICE_HANDLERS",
    "register_nonartifact_destroy_mill_and_combat_bounce_choices",
)
