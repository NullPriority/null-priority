"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-152``
(``p2-b4-32``).

1. ``BountyOfTheLuxaTriggerChoiceHandler`` — Auto-continues with
   ``BountyOfTheLuxaTriggerIntent`` (no player choice required).
2. ``FromUnderTheFloorboardsMadnessChoiceHandler`` — Prompts controller to
   cast for madness ``{X}{B}{B}`` or decline (move from exile to graveyard).
3. ``FromUnderTheFloorboardsResolveChoiceHandler`` — Auto-continues with
   ``FromUnderTheFloorboardsResolveIntent`` creating three tapped 2/2 black
   Zombie tokens and gaining 3 life (or X when madness was paid).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_32_runtime import (
    BOUNTY_OF_THE_LUXA_CAPABILITY,
    BOUNTY_OF_THE_LUXA_HANDLER_ID,
    BOUNTY_OF_THE_LUXA_NAME,
    BOUNTY_OF_THE_LUXA_OP,
    FLOORBOARDS_MADNESS_CAPABILITY,
    FLOORBOARDS_MADNESS_HANDLER_ID,
    FLOORBOARDS_MADNESS_OP,
    FLOORBOARDS_NAME,
    FLOORBOARDS_RESOLVE_CAPABILITY,
    FLOORBOARDS_RESOLVE_HANDLER_ID,
    FLOORBOARDS_RESOLVE_OP,
    BountyOfTheLuxaTriggerIntent,
    FromUnderTheFloorboardsMadnessIntent,
    FromUnderTheFloorboardsResolveIntent,
    _current_turn_sequence,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_decision(response: Any) -> tuple[str, int]:
    decision = "decline"
    x_value = 0
    if isinstance(response, Mapping):
        raw_decision = response.get("decision")
        if raw_decision is None:
            raw_decision = response.get("choice")
        if isinstance(raw_decision, str) and raw_decision in {"cast_madness", "decline"}:
            decision = raw_decision
        raw_x = response.get("x_value", 0)
        if raw_x is not None:
            try:
                x_value = max(0, int(raw_x))
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(f"Invalid x_value for madness: {raw_x!r}") from exc
    elif isinstance(response, str):
        if response not in {"cast_madness", "decline"}:
            raise SemanticChoiceError(f"Invalid madness decision: {response!r}")
        decision = response
    elif response is None:
        decision = "decline"
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    return decision, x_value


# ---------------------------------------------------------------------------
# 1. Bounty of the Luxa — first main phase trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BountyOfTheLuxaTriggerChoiceHandler:
    operation: str = BOUNTY_OF_THE_LUXA_OP
    handler_id: str = BOUNTY_OF_THE_LUXA_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.first_main_phase_flood_toggle"
    rule_references: tuple[str, ...] = ("106.1a", "121.1", "122.1", "603.2", "603.4")
    capability_dependencies: tuple[str, ...] = (BOUNTY_OF_THE_LUXA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_32_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "players.zones.hand",
        "players.zones.library",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "bounty_of_the_luxa_first_main_phase"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_152",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for Bounty of the Luxa"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": BOUNTY_OF_THE_LUXA_OP,
                    "p2_b4_32_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(
                BountyOfTheLuxaTriggerIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{BOUNTY_OF_THE_LUXA_NAME}: resolve first main phase flood toggle",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for Bounty of the Luxa"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                BountyOfTheLuxaTriggerIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. From Under the Floorboards — Madness {X}{B}{B}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsMadnessChoiceHandler:
    operation: str = FLOORBOARDS_MADNESS_OP
    handler_id: str = FLOORBOARDS_MADNESS_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.madness_xbb"
    rule_references: tuple[str, ...] = ("107.3a", "702.35a", "702.35b")
    capability_dependencies: tuple[str, ...] = (FLOORBOARDS_MADNESS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_32_version",
        "_actor",
        "_source_ref",
        "decision",
        "x_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.exile",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "from_under_the_floorboards_madness"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_152",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (madness)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        preset_decision = effect.get("decision")
        if preset_decision in {"cast_madness", "decline"}:
            x_val = max(0, int(effect.get("x_value", 0) or 0))
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FLOORBOARDS_MADNESS_OP,
                        "p2_b4_32_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "decision": str(preset_decision),
                        "x_value": x_val,
                    }
                ),
                preparation_intents=(
                    FromUnderTheFloorboardsMadnessIntent(
                        actor=actor,
                        source_ref=source_ref,
                        decision=str(preset_decision),
                        x_value=x_val,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{FLOORBOARDS_NAME}: preset madness decision {preset_decision}",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="decision",
            legal_values=("cast_madness", "decline"),
        )
        request = SemanticChoiceRequest(
            prompt=f"Cast {FLOORBOARDS_NAME} for its madness cost {{X}}{{B}}{{B}} or put it into your graveyard?",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FLOORBOARDS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FLOORBOARDS_MADNESS_OP,
                    "p2_b4_32_version": 1,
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
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (madness)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        decision, x_value = _extract_decision(response)
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                FromUnderTheFloorboardsMadnessIntent(
                    actor=actor,
                    source_ref=source_ref,
                    decision=decision,
                    x_value=x_value,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. From Under the Floorboards — Spell resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsResolveChoiceHandler:
    operation: str = FLOORBOARDS_RESOLVE_OP
    handler_id: str = FLOORBOARDS_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.zombies_and_life_madness_x"
    rule_references: tuple[str, ...] = ("107.3a", "111.1", "119.1", "702.35a")
    capability_dependencies: tuple[str, ...] = (FLOORBOARDS_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_32_version",
        "_actor",
        "_source_ref",
        "madness_paid",
        "x_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "madness_paid",
        "x_value",
    )
    mutation_path: tuple[str, ...] = (
        "cards",
        "players.zones.battlefield",
        "players.life",
        "players.stats",
    )
    replay_fixture: str = "from_under_the_floorboards_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_152",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        madness_paid = bool(effect.get("madness_paid", False))
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": FLOORBOARDS_RESOLVE_OP,
                    "p2_b4_32_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "madness_paid": madness_paid,
                    "x_value": x_value,
                }
            ),
            preparation_intents=(
                FromUnderTheFloorboardsResolveIntent(
                    actor=actor,
                    source_ref=source_ref,
                    madness_paid=madness_paid,
                    x_value=x_value,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{FLOORBOARDS_NAME}: create tapped 2/2 Zombie tokens and gain life",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        madness_paid = bool(effect.get("madness_paid", False))
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        return SemanticChoiceCompletion(
            intents=(
                FromUnderTheFloorboardsResolveIntent(
                    actor=actor,
                    source_ref=source_ref,
                    madness_paid=madness_paid,
                    x_value=x_value,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_32_CHOICE_HANDLERS = (
    BountyOfTheLuxaTriggerChoiceHandler(),
    FromUnderTheFloorboardsMadnessChoiceHandler(),
    FromUnderTheFloorboardsResolveChoiceHandler(),
)
