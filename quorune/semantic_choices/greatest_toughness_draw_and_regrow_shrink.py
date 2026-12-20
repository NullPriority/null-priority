"""Semantic choice handlers for greatest-toughness upkeep draw
(Abzan Beastmaster) and creature regrowth with toughness-scaled -X/-X
(Foul Renewal).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.greatest_toughness_draw_and_regrow_shrink import (
    ABZAN_BEASTMASTER_CAPABILITY,
    ABZAN_BEASTMASTER_HANDLER_ID,
    ABZAN_BEASTMASTER_OP,
    AbzanBeastmasterUpkeepDrawIntent,
    FOUL_RENEWAL_CAPABILITY,
    FOUL_RENEWAL_HANDLER_ID,
    FOUL_RENEWAL_NAME,
    FOUL_RENEWAL_OP,
    FoulRenewalRegrowShrinkIntent,
    is_creature_on_battlefield,
    is_graveyard_creature_owned_by,
    legal_battlefield_creature_refs,
    legal_graveyard_creature_refs,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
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
# Abzan Beastmaster
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AbzanBeastmasterChoiceHandler:
    handler_id: str = ABZAN_BEASTMASTER_HANDLER_ID
    operation: str = ABZAN_BEASTMASTER_OP
    capability: str = ABZAN_BEASTMASTER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 503.1",
        "CR 603.2",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = (ABZAN_BEASTMASTER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="abzan_beastmaster_no_choice_required"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                AbzanBeastmasterUpkeepDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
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
                AbzanBeastmasterUpkeepDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Foul Renewal
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FoulRenewalChoiceHandler:
    handler_id: str = FOUL_RENEWAL_HANDLER_ID
    operation: str = FOUL_RENEWAL_OP
    capability: str = FOUL_RENEWAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.1b",
        "CR 115.1a",
        "CR 400.7",
        "CR 608.2b",
        "CR 608.2c",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (FOUL_RENEWAL_CAPABILITY,)

    def _still_legal_pair(
        self,
        host_or_query: Any,
        controller: str,
        graveyard_creature_ref: str,
        battlefield_creature_ref: str,
    ) -> tuple[bool, bool]:
        gy_card = _card_by_ref(host_or_query, graveyard_creature_ref) if graveyard_creature_ref else None
        gy_legal = gy_card is not None and is_graveyard_creature_owned_by(
            host_or_query, gy_card, controller
        )
        bf_card = _card_by_ref(host_or_query, battlefield_creature_ref) if battlefield_creature_ref else None
        bf_legal = bf_card is not None and is_creature_on_battlefield(host_or_query, bf_card)
        return gy_legal, bf_legal

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets_explicit = bool(effect.get("targets_explicit"))
        gy_decided = targets_explicit or ("graveyard_creature_ref" in effect)
        bf_decided = targets_explicit or ("battlefield_creature_ref" in effect)
        gy_ref = str(effect.get("graveyard_creature_ref") or "")
        bf_ref = str(effect.get("battlefield_creature_ref") or "")
        had_targets_override = bool(effect["had_targets"]) if "had_targets" in effect else None

        if not gy_decided:
            legal_gy = legal_graveyard_creature_refs(host_or_query, controller)
            if not legal_gy:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="foul_renewal_no_graveyard_creature_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        FoulRenewalRegrowShrinkIntent(
                            controller=controller,
                            source_ref=source_ref,
                            graveyard_creature_ref="",
                            battlefield_creature_ref=bf_ref,
                            had_targets=bool(had_targets_override or bf_ref),
                            fizzled=True,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{FOUL_RENEWAL_NAME}: Choose target creature card in your "
                        "graveyard to return to your hand."
                    ),
                    choice=ObjectChoice(
                        field_name="graveyard_creature_ref",
                        legal_refs=legal_gy,
                        zones=("graveyard",),
                        minimum=1,
                        maximum=1,
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap(
                    {
                        "phase": "select_graveyard_creature",
                        "controller": controller,
                        "source_ref": source_ref,
                        "legal_graveyard_refs": legal_gy,
                        "bf_decided": bf_decided,
                        "battlefield_creature_ref": bf_ref,
                    }
                ),
                preparation_intents=(),
            )

        if not bf_decided:
            legal_bf = legal_battlefield_creature_refs(host_or_query)
            if not legal_bf:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="foul_renewal_no_battlefield_creature_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        FoulRenewalRegrowShrinkIntent(
                            controller=controller,
                            source_ref=source_ref,
                            graveyard_creature_ref=gy_ref,
                            battlefield_creature_ref="",
                            had_targets=bool(had_targets_override or gy_ref),
                            fizzled=True,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{FOUL_RENEWAL_NAME}: Choose target creature to get -X/-X "
                        "until end of turn."
                    ),
                    choice=ObjectChoice(
                        field_name="battlefield_creature_ref",
                        legal_refs=legal_bf,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap(
                    {
                        "phase": "select_battlefield_creature",
                        "controller": controller,
                        "source_ref": source_ref,
                        "graveyard_creature_ref": gy_ref,
                        "legal_battlefield_refs": legal_bf,
                    }
                ),
                preparation_intents=(),
            )

        had_targets = (
            bool(had_targets_override)
            if had_targets_override is not None
            else bool(gy_ref or bf_ref)
        )
        gy_legal, bf_legal = self._still_legal_pair(host_or_query, controller, gy_ref, bf_ref)
        fizzled = bool(had_targets and not gy_legal and not bf_legal)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="foul_renewal_all_targets_illegal" if fizzled else "foul_renewal_targets_ready"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                FoulRenewalRegrowShrinkIntent(
                    controller=controller,
                    source_ref=source_ref,
                    graveyard_creature_ref=gy_ref,
                    battlefield_creature_ref=bf_ref,
                    had_targets=had_targets,
                    fizzled=fizzled,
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
        phase = str(continuation_effect.get("phase") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")

        if phase == "select_graveyard_creature":
            legal = {str(r) for r in (continuation_effect.get("legal_graveyard_refs") or ())}
            chosen = _extract_single_ref(response, "graveyard_creature_ref")
            if not chosen or chosen not in legal:
                raise SemanticChoiceError(
                    f"{FOUL_RENEWAL_NAME}: illegal graveyard_creature_ref {chosen!r}"
                )
            next_effect: dict[str, Any] = {
                "op": FOUL_RENEWAL_OP,
                "controller": controller,
                "source_ref": source_ref,
                "graveyard_creature_ref": chosen,
            }
            if bool(continuation_effect.get("bf_decided")):
                next_effect["battlefield_creature_ref"] = str(
                    continuation_effect.get("battlefield_creature_ref") or ""
                )
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        if phase == "select_battlefield_creature":
            legal = {str(r) for r in (continuation_effect.get("legal_battlefield_refs") or ())}
            chosen = _extract_single_ref(response, "battlefield_creature_ref")
            if not chosen or chosen not in legal:
                raise SemanticChoiceError(
                    f"{FOUL_RENEWAL_NAME}: illegal battlefield_creature_ref {chosen!r}"
                )
            gy_ref = str(continuation_effect.get("graveyard_creature_ref") or "")
            return SemanticChoiceCompletion(
                intents=(
                    FoulRenewalRegrowShrinkIntent(
                        controller=controller,
                        source_ref=source_ref,
                        graveyard_creature_ref=gy_ref,
                        battlefield_creature_ref=chosen,
                        had_targets=True,
                        fizzled=False,
                    ),
                ),
            )

        raise SemanticChoiceError(
            f"{FOUL_RENEWAL_NAME}: unknown choice phase {phase!r}"
        )


GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS: tuple[Any, ...] = (
    AbzanBeastmasterChoiceHandler(),
    FoulRenewalChoiceHandler(),
)


def register_greatest_toughness_draw_and_regrow_shrink_choices(registry: Any) -> None:
    """Register Abzan Beastmaster and Foul Renewal choice handlers."""
    for handler in GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "AbzanBeastmasterChoiceHandler",
    "FoulRenewalChoiceHandler",
    "GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_CHOICE_HANDLERS",
    "register_greatest_toughness_draw_and_regrow_shrink_choices",
)
