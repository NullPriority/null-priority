"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-246``
(``p2-b6-06``).

1. ``GomaFadaVanguardChoiceHandler`` — Triggered ability when Goma Fada
   Vanguard attacks: choose target creature an opponent controls with power
   less than or equal to the number of Warriors you control; it can't block
   this turn.
2. ``GraveStrengthChoiceHandler`` — Sorcery: choose target creature, mill
   three cards, then put a +1/+1 counter on that creature for each creature
   card in your graveyard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_combat_triggers_10_runtime import (
    GOMA_FADA_VANGUARD_CAPABILITY,
    GOMA_FADA_VANGUARD_HANDLER_ID,
    GOMA_FADA_VANGUARD_NAME,
    GOMA_FADA_VANGUARD_OP,
    GRAVE_STRENGTH_CAPABILITY,
    GRAVE_STRENGTH_HANDLER_ID,
    GRAVE_STRENGTH_MILL_COUNT,
    GRAVE_STRENGTH_NAME,
    GRAVE_STRENGTH_OP,
    GomaFadaVanguardIntent,
    GraveStrengthIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_goma_fada_vanguard_targets,
    legal_grave_strength_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_ref(response: Any) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in ("target_ref", "selected", "refs", "value", "object_ref"):
            if key in response:
                val = response[key]
                if val is None:
                    return ""
                if isinstance(val, (list, tuple)):
                    return str(val[0]) if val else ""
                return str(val)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Goma Fada Vanguard — attacks trigger: target creature can't block
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GomaFadaVanguardChoiceHandler:
    operation: str = GOMA_FADA_VANGUARD_OP
    handler_id: str = GOMA_FADA_VANGUARD_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks.target_opponent_creature_power_le_warriors_cant_block"
    rule_references: tuple[str, ...] = ("508.1", "509.1b", "603.2", "608.2b")
    capability_dependencies: tuple[str, ...] = (GOMA_FADA_VANGUARD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_06_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_turn_sequence",
        "target_ref",
        "warrior_count",
        "legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "warrior_count",
        "legal_refs",
        "turn_sequence",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "goma_fada_vanguard_cant_block"

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        actor: str,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        del instruction_pointer
        if effect.get("p2_b6_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_06_version for {GOMA_FADA_VANGUARD_NAME}"
            )
        source_ref = str(effect.get("_source_ref") or getattr(item, "source_object_id", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("_turn_sequence") or _current_turn_sequence(host))
        legal_refs, warrior_count = legal_goma_fada_vanguard_targets(host, actor)

        preselected = str(effect.get("_target_ref") or effect.get("target_ref") or "")
        if preselected:
            continuation = FrozenMap(
                {
                    "op": GOMA_FADA_VANGUARD_OP,
                    "p2_b6_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_stack_ref": stack_ref,
                    "_turn_sequence": turn_seq,
                    "target_ref": preselected,
                    "warrior_count": warrior_count,
                    "legal_refs": legal_refs,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="preselected_target"),
                continuation_effect=continuation,
            )

        if not legal_refs:
            continuation = FrozenMap(
                {
                    "op": GOMA_FADA_VANGUARD_OP,
                    "p2_b6_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_stack_ref": stack_ref,
                    "_turn_sequence": turn_seq,
                    "target_ref": "",
                    "warrior_count": warrior_count,
                    "legal_refs": (),
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=continuation,
            )

        continuation = FrozenMap(
            {
                "op": GOMA_FADA_VANGUARD_OP,
                "p2_b6_06_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_turn_sequence": turn_seq,
                "target_ref": "",
                "warrior_count": warrior_count,
                "legal_refs": legal_refs,
            }
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GOMA_FADA_VANGUARD_NAME}: choose target creature an opponent "
                f"controls with power <= {warrior_count} that can't block this turn."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOMA_FADA_VANGUARD_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "warrior_count": warrior_count,
                    "legal_refs": legal_refs,
                    "turn_sequence": turn_seq,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str,
        instruction_pointer: int = 0,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b6_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_06_version for {GOMA_FADA_VANGUARD_NAME}"
            )
        source_ref = str(effect.get("_source_ref") or getattr(item, "source_object_id", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("_turn_sequence") or _current_turn_sequence(host))
        warrior_count = int(effect.get("warrior_count") or 0)
        legal_refs = tuple(str(r) for r in (effect.get("legal_refs") or ()))

        selected = _extract_selected_ref(response) or str(effect.get("target_ref") or "")
        if legal_refs and selected and selected not in legal_refs:
            # Allow passing if preselected was already validated or raise on illegal explicit pick
            if not effect.get("target_ref"):
                raise SemanticChoiceError(
                    f"Illegal target {selected!r} for {GOMA_FADA_VANGUARD_NAME}"
                )

        intent = GomaFadaVanguardIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=selected,
            warrior_count=warrior_count,
            turn_sequence=turn_seq,
            stack_ref=stack_ref,
            instruction_pointer=instruction_pointer,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Grave Strength — target creature, mill 3, +1/+1 per creature card in GY
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GraveStrengthChoiceHandler:
    operation: str = GRAVE_STRENGTH_OP
    handler_id: str = GRAVE_STRENGTH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.target_creature_mill_three_then_plus_one_per_gy_creature"
    rule_references: tuple[str, ...] = ("122.1a", "608.2b", "608.2c", "701.17a")
    capability_dependencies: tuple[str, ...] = (GRAVE_STRENGTH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_06_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "target_ref",
        "mill_count",
        "legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mill_count",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("players.zones", "cards.counters")
    replay_fixture: str = "grave_strength_mill_and_counters"

    def prepare(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        *,
        actor: str,
        instruction_pointer: int = 0,
    ) -> SemanticChoicePreparation:
        del instruction_pointer
        if effect.get("p2_b6_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_06_version for {GRAVE_STRENGTH_NAME}"
            )
        source_ref = str(effect.get("_source_ref") or getattr(item, "source_object_id", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_grave_strength_targets(host)

        preselected = str(effect.get("_target_ref") or effect.get("target_ref") or "")
        if preselected:
            continuation = FrozenMap(
                {
                    "op": GRAVE_STRENGTH_OP,
                    "p2_b6_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_stack_ref": stack_ref,
                    "target_ref": preselected,
                    "mill_count": GRAVE_STRENGTH_MILL_COUNT,
                    "legal_refs": legal_refs,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="preselected_target"),
                continuation_effect=continuation,
            )

        if not legal_refs:
            continuation = FrozenMap(
                {
                    "op": GRAVE_STRENGTH_OP,
                    "p2_b6_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_stack_ref": stack_ref,
                    "target_ref": "",
                    "mill_count": GRAVE_STRENGTH_MILL_COUNT,
                    "legal_refs": (),
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=continuation,
            )

        continuation = FrozenMap(
            {
                "op": GRAVE_STRENGTH_OP,
                "p2_b6_06_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "target_ref": "",
                "mill_count": GRAVE_STRENGTH_MILL_COUNT,
                "legal_refs": legal_refs,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{GRAVE_STRENGTH_NAME}: choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GRAVE_STRENGTH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mill_count": GRAVE_STRENGTH_MILL_COUNT,
                    "legal_refs": legal_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=continuation,
        )

    def complete(
        self,
        host: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str,
        instruction_pointer: int = 0,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b6_06_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_06_version for {GRAVE_STRENGTH_NAME}"
            )
        source_ref = str(effect.get("_source_ref") or getattr(item, "source_object_id", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(item, "ref", "") or "")
        legal_refs = tuple(str(r) for r in (effect.get("legal_refs") or ()))
        mill_count = int(effect.get("mill_count") or GRAVE_STRENGTH_MILL_COUNT)

        selected = _extract_selected_ref(response) or str(effect.get("target_ref") or "")
        if legal_refs and selected and selected not in legal_refs:
            if not effect.get("target_ref"):
                raise SemanticChoiceError(
                    f"Illegal target {selected!r} for {GRAVE_STRENGTH_NAME}"
                )

        # Ensure preselected target actually exists if we have no legal_refs list
        if selected and _card_by_object_id_or_ref(host, selected) is None and not effect.get("target_ref"):
            raise SemanticChoiceError(
                f"Target {selected!r} not found for {GRAVE_STRENGTH_NAME}"
            )

        intent = GraveStrengthIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=selected,
            mill_count=mill_count,
            stack_ref=stack_ref,
            instruction_pointer=instruction_pointer,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B6_06_CHOICE_HANDLERS: tuple[Any, ...] = (
    GomaFadaVanguardChoiceHandler(),
    GraveStrengthChoiceHandler(),
)
