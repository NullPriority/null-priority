"""Semantic choice handlers for Predator's Rapport (choose target creature you
control to gain life equal to its power plus toughness at resolution) and Awe
for the Guilds (monocolored creatures can't block this turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.power_toughness_lifegain_and_monocolor_block_lock import (
    AWE_FOR_THE_GUILDS_CAPABILITY,
    AWE_FOR_THE_GUILDS_HANDLER_ID,
    AWE_FOR_THE_GUILDS_NAME,
    AWE_FOR_THE_GUILDS_OP,
    AweForTheGuildsIntent,
    PREDATORS_RAPPORT_CAPABILITY,
    PREDATORS_RAPPORT_HANDLER_ID,
    PREDATORS_RAPPORT_NAME,
    PREDATORS_RAPPORT_OP,
    PredatorsRapportIntent,
    legal_controlled_creature_refs,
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
# Predator's Rapport
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PredatorsRapportChoiceHandler:
    handler_id: str = PREDATORS_RAPPORT_HANDLER_ID
    operation: str = PREDATORS_RAPPORT_OP
    capability: str = PREDATORS_RAPPORT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.1b",
        "CR 115.1a",
        "CR 119.3",
        "CR 119.4b",
        "CR 608.2b",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = (PREDATORS_RAPPORT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_controlled_creature_refs(host_or_query, controller)

        explicit_target = ""
        has_explicit = False
        if "target_ref" in effect:
            has_explicit = True
            explicit_target = str(effect.get("target_ref") or "")
        elif "target_refs" in effect:
            has_explicit = True
            raw_refs = effect.get("target_refs") or ()
            if isinstance(raw_refs, (list, tuple)) and raw_refs:
                explicit_target = str(raw_refs[0] or "")

        if has_explicit:
            had_target_override = (
                bool(effect["had_target"]) if "had_target" in effect else None
            )
            if had_target_override is None and explicit_target and explicit_target not in legal_refs:
                raise SemanticChoiceError(
                    f"{PREDATORS_RAPPORT_NAME}: illegal target ref {explicit_target!r} "
                    "(must be a creature you control on the battlefield)"
                )
            had_target = (
                had_target_override if had_target_override is not None else bool(explicit_target)
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="predators_rapport_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    PredatorsRapportIntent(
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
                auto_continue=AutoContinue(reason="predators_rapport_no_legal_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    PredatorsRapportIntent(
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
                f"{PREDATORS_RAPPORT_NAME}: Choose target creature you control "
                "(you gain life equal to its power plus its toughness)."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "phase": "choose_target_creature",
                }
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
                f"{PREDATORS_RAPPORT_NAME}: illegal target ref {chosen!r} "
                "(must be a creature you control on the battlefield)"
            )
        return SemanticChoiceCompletion(
            intents=(
                PredatorsRapportIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen,
                    had_target=True,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Awe for the Guilds
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AweForTheGuildsChoiceHandler:
    handler_id: str = AWE_FOR_THE_GUILDS_HANDLER_ID
    operation: str = AWE_FOR_THE_GUILDS_OP
    capability: str = AWE_FOR_THE_GUILDS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.2a",
        "CR 105.2b",
        "CR 105.2c",
        "CR 509.1b",
        "CR 611.2a",
        "CR 611.2c",
    )
    capability_dependencies: tuple[str, ...] = (AWE_FOR_THE_GUILDS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="awe_for_the_guilds_no_choice"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                AweForTheGuildsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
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
        raise SemanticChoiceError(
            f"{AWE_FOR_THE_GUILDS_NAME}: does not expect a choice response"
        )


POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS: tuple[Any, ...] = (
    PredatorsRapportChoiceHandler(),
    AweForTheGuildsChoiceHandler(),
)


def register_power_toughness_lifegain_and_monocolor_block_lock_choices(registry: Any) -> None:
    """Register Predator's Rapport and Awe for the Guilds choice handlers."""
    for handler in POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "AweForTheGuildsChoiceHandler",
    "POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS",
    "PredatorsRapportChoiceHandler",
    "register_power_toughness_lifegain_and_monocolor_block_lock_choices",
)
