"""Semantic choice handlers for end-step bolster scaled by tapped creatures
(Dragonscale General) and mutual toughness-based damage (Grim Contest).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.end_step_bolster_and_toughness_fight import (
    DRAGONSCALE_GENERAL_CAPABILITY,
    DRAGONSCALE_GENERAL_HANDLER_ID,
    DRAGONSCALE_GENERAL_NAME,
    DRAGONSCALE_GENERAL_OP,
    DragonscaleGeneralEndStepBolsterIntent,
    GRIM_CONTEST_CAPABILITY,
    GRIM_CONTEST_HANDLER_ID,
    GRIM_CONTEST_NAME,
    GRIM_CONTEST_OP,
    GrimContestToughnessFightIntent,
    controlled_creature_refs,
    is_creature_on_battlefield,
    least_toughness_controlled_creature_refs,
    opponent_creature_refs,
    tapped_controlled_creature_count,
)
from ..semantic_runtime.semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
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
# Dragonscale General
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DragonscaleGeneralChoiceHandler:
    handler_id: str = DRAGONSCALE_GENERAL_HANDLER_ID
    operation: str = DRAGONSCALE_GENERAL_OP
    capability: str = DRAGONSCALE_GENERAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 513.1",
        "CR 603.2",
        "CR 608.2c",
        "CR 608.2h",
        "CR 701.39a",
    )
    capability_dependencies: tuple[str, ...] = (DRAGONSCALE_GENERAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        bolster_amount = tapped_controlled_creature_count(host_or_query, controller)
        min_tough, least_refs = least_toughness_controlled_creature_refs(host_or_query, controller)

        if bolster_amount <= 0 or not least_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "dragonscale_general_no_creatures"
                        if not least_refs
                        else "dragonscale_general_zero_tapped_creatures"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DragonscaleGeneralEndStepBolsterIntent(
                        controller=controller,
                        source_ref=source_ref,
                        chosen_creature_ref="",
                    ),
                ),
            )

        if len(least_refs) == 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="dragonscale_general_single_least_toughness"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    DragonscaleGeneralEndStepBolsterIntent(
                        controller=controller,
                        source_ref=source_ref,
                        chosen_creature_ref=least_refs[0],
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DRAGONSCALE_GENERAL_NAME}: Choose a creature you control with the least "
                    f"toughness ({min_tough}) to bolster {bolster_amount}."
                ),
                choice=ObjectChoice(
                    field_name="chosen_creature_ref",
                    legal_refs=least_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "operation": self.operation,
                        "bolster_amount": bolster_amount,
                        "min_toughness": min_tough,
                        "legal_refs": least_refs,
                    }
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_refs": least_refs,
                }
            ),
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
        legal = {str(r) for r in (continuation_effect.get("legal_refs") or ())}
        chosen = _extract_single_ref(response, "chosen_creature_ref")
        if not chosen or chosen not in legal:
            raise SemanticChoiceError(
                f"{DRAGONSCALE_GENERAL_NAME}: illegal chosen_creature_ref {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DragonscaleGeneralEndStepBolsterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_creature_ref=chosen,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Grim Contest
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GrimContestChoiceHandler:
    handler_id: str = GRIM_CONTEST_HANDLER_ID
    operation: str = GRIM_CONTEST_OP
    capability: str = GRIM_CONTEST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3e",
        "CR 608.2b",
        "CR 608.2c",
    )
    capability_dependencies: tuple[str, ...] = (GRIM_CONTEST_CAPABILITY,)

    def _still_legal_pair(
        self,
        host_or_query: Any,
        controller: str,
        controlled_ref: str,
        opponent_ref: str,
    ) -> tuple[bool, bool]:
        ctrl_card = _card_by_ref(host_or_query, controlled_ref) if controlled_ref else None
        ctrl_legal = (
            ctrl_card is not None
            and is_creature_on_battlefield(host_or_query, ctrl_card)
            and _card_controller(ctrl_card) == controller
        )
        opp_card = _card_by_ref(host_or_query, opponent_ref) if opponent_ref else None
        opp_ctrl = _card_controller(opp_card) if opp_card is not None else ""
        opp_legal = (
            opp_card is not None
            and is_creature_on_battlefield(host_or_query, opp_card)
            and bool(opp_ctrl)
            and opp_ctrl != controller
        )
        return ctrl_legal, opp_legal

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets_explicit = bool(effect.get("targets_explicit"))
        ctrl_decided = targets_explicit or ("controlled_creature_ref" in effect)
        opp_decided = targets_explicit or ("opponent_creature_ref" in effect)
        ctrl_ref = str(effect.get("controlled_creature_ref") or "")
        opp_ref = str(effect.get("opponent_creature_ref") or "")
        had_targets_override = bool(effect["had_targets"]) if "had_targets" in effect else None

        if not ctrl_decided:
            legal_ctrl = controlled_creature_refs(host_or_query, controller)
            if not legal_ctrl:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="grim_contest_no_controlled_creature_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        GrimContestToughnessFightIntent(
                            controller=controller,
                            source_ref=source_ref,
                            controlled_creature_ref="",
                            opponent_creature_ref=opp_ref,
                            had_targets=bool(had_targets_override or opp_ref),
                            fizzled=True,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{GRIM_CONTEST_NAME}: Choose target creature you control.",
                    choice=ObjectChoice(
                        field_name="controlled_creature_ref",
                        legal_refs=legal_ctrl,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap(
                    {
                        "phase": "select_controlled_creature",
                        "controller": controller,
                        "source_ref": source_ref,
                        "legal_controlled_refs": legal_ctrl,
                        "opp_decided": opp_decided,
                        "opponent_creature_ref": opp_ref,
                    }
                ),
                preparation_intents=(),
            )

        if not opp_decided:
            legal_opp = opponent_creature_refs(host_or_query, controller)
            if not legal_opp:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="grim_contest_no_opponent_creature_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        GrimContestToughnessFightIntent(
                            controller=controller,
                            source_ref=source_ref,
                            controlled_creature_ref=ctrl_ref,
                            opponent_creature_ref="",
                            had_targets=bool(had_targets_override or ctrl_ref),
                            fizzled=True,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{GRIM_CONTEST_NAME}: Choose target creature an opponent controls.",
                    choice=ObjectChoice(
                        field_name="opponent_creature_ref",
                        legal_refs=legal_opp,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap(
                    {
                        "phase": "select_opponent_creature",
                        "controller": controller,
                        "source_ref": source_ref,
                        "controlled_creature_ref": ctrl_ref,
                        "legal_opponent_refs": legal_opp,
                    }
                ),
                preparation_intents=(),
            )

        had_targets = (
            bool(had_targets_override)
            if had_targets_override is not None
            else bool(ctrl_ref or opp_ref)
        )
        ctrl_legal, opp_legal = self._still_legal_pair(host_or_query, controller, ctrl_ref, opp_ref)
        fizzled = bool(not ctrl_legal or not opp_legal)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="grim_contest_target_illegal" if fizzled else "grim_contest_targets_ready"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                GrimContestToughnessFightIntent(
                    controller=controller,
                    source_ref=source_ref,
                    controlled_creature_ref=ctrl_ref,
                    opponent_creature_ref=opp_ref,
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

        if phase == "select_controlled_creature":
            legal = {str(r) for r in (continuation_effect.get("legal_controlled_refs") or ())}
            chosen = _extract_single_ref(response, "controlled_creature_ref")
            if not chosen or chosen not in legal:
                raise SemanticChoiceError(
                    f"{GRIM_CONTEST_NAME}: illegal controlled_creature_ref {chosen!r}"
                )
            next_effect: dict[str, Any] = {
                "op": GRIM_CONTEST_OP,
                "controller": controller,
                "source_ref": source_ref,
                "controlled_creature_ref": chosen,
            }
            if bool(continuation_effect.get("opp_decided")):
                next_effect["opponent_creature_ref"] = str(
                    continuation_effect.get("opponent_creature_ref") or ""
                )
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        if phase == "select_opponent_creature":
            legal = {str(r) for r in (continuation_effect.get("legal_opponent_refs") or ())}
            chosen = _extract_single_ref(response, "opponent_creature_ref")
            if not chosen or chosen not in legal:
                raise SemanticChoiceError(
                    f"{GRIM_CONTEST_NAME}: illegal opponent_creature_ref {chosen!r}"
                )
            ctrl_ref = str(continuation_effect.get("controlled_creature_ref") or "")
            return SemanticChoiceCompletion(
                intents=(
                    GrimContestToughnessFightIntent(
                        controller=controller,
                        source_ref=source_ref,
                        controlled_creature_ref=ctrl_ref,
                        opponent_creature_ref=chosen,
                        had_targets=True,
                        fizzled=False,
                    ),
                ),
            )

        raise SemanticChoiceError(
            f"{GRIM_CONTEST_NAME}: unknown choice phase {phase!r}"
        )


END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS: tuple[Any, ...] = (
    DragonscaleGeneralChoiceHandler(),
    GrimContestChoiceHandler(),
)


def register_end_step_bolster_and_toughness_fight_choices(registry: Any) -> None:
    """Register Dragonscale General and Grim Contest choice handlers."""
    for handler in END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "DragonscaleGeneralChoiceHandler",
    "END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS",
    "GrimContestChoiceHandler",
    "register_end_step_bolster_and_toughness_fight_choices",
)
