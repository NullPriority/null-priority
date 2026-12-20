"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-150``
(``p2-b4-30``).

1. ``TayamEtbVigilanceCounterChoiceHandler`` — Auto-continues with
   ``TayamEtbVigilanceCounterIntent`` adding a vigilance counter to each other
   creature entering the battlefield under your control.
2. ``TayamMillReturnChoiceHandler`` — Supports both single-shot resolution
   (when ``return_ref`` is pre-supplied) and two-phase CR 608.2c resolution
   (mill 3 first via ``TayamPayAndMillIntent`` + prepend ``phase='return'``,
   then prompt ``ObjectChoice`` over eligible permanent cards with MV <= 3 in
   the graveyard including newly milled cards).
3. ``ZenithFlareChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   select any legal target (player in game, creature, planeswalker, or battle)
   or auto-continues if ``target_ref`` is already supplied.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_30_runtime import (
    TAYAM_ACTIVATE_CAPABILITY,
    TAYAM_ACTIVATE_HANDLER_ID,
    TAYAM_ACTIVATE_OP,
    TAYAM_ETB_CAPABILITY,
    TAYAM_ETB_HANDLER_ID,
    TAYAM_ETB_OP,
    TAYAM_NAME,
    ZENITH_FLARE_CAPABILITY,
    ZENITH_FLARE_HANDLER_ID,
    ZENITH_FLARE_NAME,
    ZENITH_FLARE_OP,
    TayamEtbVigilanceCounterIntent,
    TayamMillReturnIntent,
    TayamPayAndMillIntent,
    TayamReturnPermanentIntent,
    ZenithFlareIntent,
    eligible_tayam_graveyard_cards,
    legal_zenith_flare_targets,
    normalize_counter_removals,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "target_ref", "object_ref", "return_ref"):
            val = response.get(key)
            if val is not None and str(val):
                return str(val)
        for key in ("selected_refs", "target_refs", "refs"):
            val = response.get(key)
            if isinstance(val, (list, tuple)) and val:
                return str(val[0])
        return ""
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Tayam, Luminous Enigma — ETB vigilance counter replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TayamEtbVigilanceCounterChoiceHandler:
    operation: str = TAYAM_ETB_OP
    handler_id: str = TAYAM_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.etb_additional_vigilance_counter"
    rule_references: tuple[str, ...] = ("122.1", "614.1c", "614.12")
    capability_dependencies: tuple[str, ...] = (TAYAM_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_30_version",
        "_actor",
        "_source_ref",
        "entering_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "entering_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "tayam_etb_vigilance_counter"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_150",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (ETB vigilance counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TAYAM_ETB_OP,
                    "p2_b4_30_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "entering_ref": entering_ref,
                }
            ),
            preparation_intents=(
                TayamEtbVigilanceCounterIntent(
                    actor=actor,
                    source_ref=source_ref,
                    entering_ref=entering_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TAYAM_NAME}: apply ETB vigilance counter replacement",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (ETB vigilance counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                TayamEtbVigilanceCounterIntent(
                    actor=actor,
                    source_ref=source_ref,
                    entering_ref=entering_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Tayam, Luminous Enigma — activated mill 3 + return permanent MV <= 3
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TayamMillReturnChoiceHandler:
    operation: str = TAYAM_ACTIVATE_OP
    handler_id: str = TAYAM_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.remove_counters_mill_return_mv3"
    rule_references: tuple[str, ...] = ("122.1", "202.3", "602.2", "608.2c", "701.13")
    capability_dependencies: tuple[str, ...] = (TAYAM_ACTIVATE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_30_version",
        "_actor",
        "_source_ref",
        "phase",
        "counter_removals",
        "return_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.counters", "players.zones", "players.stats")
    replay_fixture: str = "tayam_mill_return_mv3"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_150",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (mill and return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        phase = str(effect.get("phase") or "mill_and_return")
        removals = normalize_counter_removals(effect.get("counter_removals"))
        return_ref = str(effect.get("return_ref") or "")

        # Phase 2: after milling 3, choose a permanent card with MV <= 3 from graveyard.
        if phase == "return":
            candidates = eligible_tayam_graveyard_cards(context, actor)
            candidate_refs = tuple(str(c.ref) for c in candidates)
            if not candidate_refs:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": TAYAM_ACTIVATE_OP,
                            "p2_b4_30_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "phase": "return",
                            "return_ref": "",
                        }
                    ),
                    preparation_intents=(
                        TayamReturnPermanentIntent(
                            actor=actor,
                            source_ref=source_ref,
                            return_ref="",
                        ),
                    ),
                    auto_continue=AutoContinue(
                        reason=f"{TAYAM_NAME}: no eligible permanent card with MV <= 3 in graveyard",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="return_ref",
                legal_refs=candidate_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose a permanent card with mana value 3 or less from your graveyard for {TAYAM_NAME}",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TAYAM_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "candidate_refs": candidate_refs,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TAYAM_ACTIVATE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "phase": "return",
                    }
                ),
                auto_continue=None,
            )

        # Single-shot path when return_ref is already provided.
        if return_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TAYAM_ACTIVATE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "phase": "mill_and_return",
                        "counter_removals": removals,
                        "return_ref": return_ref,
                    }
                ),
                preparation_intents=(
                    TayamMillReturnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        counter_removals=removals,
                        return_ref=return_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{TAYAM_NAME}: mill 3 and return pre-selected permanent card",
                    prepend_effects=(),
                ),
            )

        # Two-phase CR 608.2c path: pay 3 counters & mill 3 now, then choose return card.
        followup = FrozenMap(
            {
                "op": TAYAM_ACTIVATE_OP,
                "p2_b4_30_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "phase": "return",
            }
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TAYAM_ACTIVATE_OP,
                    "p2_b4_30_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "phase": "mill_and_return",
                    "counter_removals": removals,
                }
            ),
            preparation_intents=(
                TayamPayAndMillIntent(
                    actor=actor,
                    source_ref=source_ref,
                    counter_removals=removals,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TAYAM_NAME}: remove 3 counters and mill 3 before choosing graveyard card",
                prepend_effects=(followup,),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (mill and return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        phase = str(effect.get("phase") or "return")
        selected = _extract_single_ref(response, "return_ref")

        if phase == "return":
            legal_refs = {c.ref for c in eligible_tayam_graveyard_cards(context, actor)}
            chosen = selected if selected in legal_refs else ""
            return SemanticChoiceCompletion(
                intents=(
                    TayamReturnPermanentIntent(
                        actor=actor,
                        source_ref=source_ref,
                        return_ref=chosen,
                    ),
                ),
                prepend_effects=(),
            )

        removals = normalize_counter_removals(effect.get("counter_removals"))
        return SemanticChoiceCompletion(
            intents=(
                TayamMillReturnIntent(
                    actor=actor,
                    source_ref=source_ref,
                    counter_removals=removals,
                    return_ref=selected,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Zenith Flare
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZenithFlareChoiceHandler:
    operation: str = ZENITH_FLARE_OP
    handler_id: str = ZENITH_FLARE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.cycling_count_damage_and_lifegain"
    rule_references: tuple[str, ...] = ("115.4", "119.3", "608.2b", "702.29")
    capability_dependencies: tuple[str, ...] = (ZENITH_FLARE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_30_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("players.life", "cards.marked_damage", "cards.counters", "players.stats")
    replay_fixture: str = "zenith_flare_cycling_damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_150",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Zenith Flare"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ZENITH_FLARE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(
                    ZenithFlareIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{ZENITH_FLARE_NAME}: target pre-selected on cast",
                    prepend_effects=(),
                ),
            )

        candidates = legal_zenith_flare_targets(context)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ZENITH_FLARE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                    }
                ),
                preparation_intents=(
                    ZenithFlareIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{ZENITH_FLARE_NAME}: no legal targets",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=candidates,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose any target for {ZENITH_FLARE_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": ZENITH_FLARE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ZENITH_FLARE_OP,
                    "p2_b4_30_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Zenith Flare"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        return SemanticChoiceCompletion(
            intents=(
                ZenithFlareIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_30_CHOICE_HANDLERS = (
    TayamEtbVigilanceCounterChoiceHandler(),
    TayamMillReturnChoiceHandler(),
    ZenithFlareChoiceHandler(),
)
