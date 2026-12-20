"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-215``
(``p2-b5-35``).

1. ``WisecrackChoiceHandler`` — Prompts controller to choose a target creature
   to deal damage equal to its power to itself (and, if attacking, Wisecrack
   deals 2 damage to that creature's controller).
2. ``X23DeadlyWeaponChoiceHandler`` — Auto-continues with an
   ``X23DeadlyWeaponIntent`` placing a +1/+1 counter on both the entering
   other Mutant and X-23.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_combat_triggers_02_runtime import (
    WISECRACK_CAPABILITY,
    WISECRACK_HANDLER_ID,
    WISECRACK_NAME,
    WISECRACK_OP,
    X23_DEADLY_WEAPON_CAPABILITY,
    X23_DEADLY_WEAPON_HANDLER_ID,
    X23_DEADLY_WEAPON_NAME,
    X23_DEADLY_WEAPON_OP,
    WisecrackIntent,
    X23DeadlyWeaponIntent,
    _current_turn_sequence,
    legal_creatures_on_battlefield,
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
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Wisecrack — target creature deals power to self; 2 to controller if attacking
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WisecrackChoiceHandler:
    operation: str = WISECRACK_OP
    handler_id: str = WISECRACK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.creature_self_damage"
    rule_references: tuple[str, ...] = ("120.3", "508.1", "608.2b")
    capability_dependencies: tuple[str, ...] = (WISECRACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_35_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "combat.attackers")
    replay_fixture: str = "wisecrack_target_creature"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_35_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_35_version for {WISECRACK_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )

        continuation = FrozenMap(
            {
                "op": WISECRACK_OP,
                "p2_b5_35_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )

        if not legal:
            intent = WisecrackIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature for {WISECRACK_NAME}: it deals damage equal "
                f"to its power to itself (and 2 to its controller if attacking)."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WISECRACK_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_35_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_35_version for {WISECRACK_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{WISECRACK_NAME}: illegal target creature {target_ref!r}"
            )
        intent = WisecrackIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. X-23, Deadly Weapon — ETB other Mutant -> +1/+1 counter on both
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class X23DeadlyWeaponChoiceHandler:
    operation: str = X23_DEADLY_WEAPON_OP
    handler_id: str = X23_DEADLY_WEAPON_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb_counters_both"
    rule_references: tuple[str, ...] = ("122.1a", "603.2", "603.6a")
    capability_dependencies: tuple[str, ...] = (X23_DEADLY_WEAPON_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_35_version",
        "_actor",
        "_source_ref",
        "entering_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "x23_deadly_weapon_etb"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_35_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_35_version for {X23_DEADLY_WEAPON_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        intent = X23DeadlyWeaponIntent(
            source_ref=source_ref,
            controller=actor,
            entering_ref=entering_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="x23_deadly_weapon_auto_counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_35_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_35_version for {X23_DEADLY_WEAPON_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        intent = X23DeadlyWeaponIntent(
            source_ref=source_ref,
            controller=actor,
            entering_ref=entering_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_35_CHOICE_HANDLERS = (
    WisecrackChoiceHandler(),
    X23DeadlyWeaponChoiceHandler(),
)
