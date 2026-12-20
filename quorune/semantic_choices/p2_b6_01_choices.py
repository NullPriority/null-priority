"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-241``
(``p2-b6-01``).

1. ``SlimyPiperChoiceHandler`` — Attack trigger with no player choice; resolves
   +1/+1 until end of turn, or +2/+2 and indestructible until end of turn
   instead if the controller controls four or more creatures.
2. ``BattlefieldScavengerExertChoiceHandler`` — Optional exert decision as
   Battlefield Scavenger attacks.
3. ``BattlefieldScavengerLootChoiceHandler`` — Optional discard-a-card choice
   when you exert a creature; if you discard, draw a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_01_runtime import (
    BATTLEFIELD_SCAVENGER_EXERT_CAPABILITY,
    BATTLEFIELD_SCAVENGER_EXERT_HANDLER_ID,
    BATTLEFIELD_SCAVENGER_EXERT_OP,
    BATTLEFIELD_SCAVENGER_LOOT_CAPABILITY,
    BATTLEFIELD_SCAVENGER_LOOT_HANDLER_ID,
    BATTLEFIELD_SCAVENGER_LOOT_OP,
    BATTLEFIELD_SCAVENGER_NAME,
    BATTLEFIELD_SCAVENGER_OPTION_DECLINE,
    SLIMY_PIPER_CAPABILITY,
    SLIMY_PIPER_HANDLER_ID,
    SLIMY_PIPER_NAME,
    SLIMY_PIPER_OP,
    BattlefieldScavengerExertIntent,
    BattlefieldScavengerLootIntent,
    SlimyPiperAttackIntent,
    _current_turn_sequence,
    legal_discard_refs_in_hand,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_str(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ""
                if isinstance(val, (list, tuple)):
                    return str(val[0]) if val else ""
                return str(val)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_str_tuple(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x)
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ()
                if isinstance(val, str):
                    return (val,) if val else ()
                if isinstance(val, (list, tuple)):
                    return tuple(str(x) for x in val if x)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Slimy Piper
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SlimyPiperChoiceHandler:
    operation: str = SLIMY_PIPER_OP
    handler_id: str = SLIMY_PIPER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.self_pump_or_bigger_indestructible"
    rule_references: tuple[str, ...] = ("508.3a", "603.2", "613.1f", "613.4c", "702.12")
    capability_dependencies: tuple[str, ...] = (SLIMY_PIPER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_01_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "creature_count",
        "power_delta",
        "toughness_delta",
        "gains_indestructible",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations.power_mod",
        "cards.annotations.toughness_mod",
        "cards.annotations.temporary_modifiers",
        "cards.annotations.temporary_keywords",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {SLIMY_PIPER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = SlimyPiperAttackIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": SLIMY_PIPER_OP,
                    "p2_b6_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="slimy_piper_attack_resolved",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {SLIMY_PIPER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                SlimyPiperAttackIntent(
                    actor=actor,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Battlefield Scavenger — Optional attack exert
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BattlefieldScavengerExertChoiceHandler:
    operation: str = BATTLEFIELD_SCAVENGER_EXERT_OP
    handler_id: str = BATTLEFIELD_SCAVENGER_EXERT_HANDLER_ID
    schema_version: int = 1
    family: str = "static.combat.attack_exert"
    rule_references: tuple[str, ...] = ("508.1g", "701.43a", "701.43b")
    capability_dependencies: tuple[str, ...] = (BATTLEFIELD_SCAVENGER_EXERT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_01_version",
        "_actor",
        "_source_ref",
        "exert_decision",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations.exerted_by",
        "cards.annotations.skip_next_untap_of",
        "players.stats",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (exert)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "exert_decision" in effect:
            raw_decision = _extract_str(effect, "exert_decision").strip().lower()
            if raw_decision not in ("exert", BATTLEFIELD_SCAVENGER_OPTION_DECLINE):
                raise SemanticChoiceError(
                    f"Illegal exert_decision for {BATTLEFIELD_SCAVENGER_NAME}: {raw_decision!r}"
                )
            intent = BattlefieldScavengerExertIntent(
                actor=actor,
                source_ref=source_ref,
                exert=(raw_decision == "exert"),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BATTLEFIELD_SCAVENGER_EXERT_OP,
                        "p2_b6_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "exert_decision": raw_decision,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_exert_decision",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{BATTLEFIELD_SCAVENGER_NAME}: exert this creature as it attacks?",
            choice=ScalarChoice(
                field_name="exert_decision",
                legal_values=("exert", BATTLEFIELD_SCAVENGER_OPTION_DECLINE),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BATTLEFIELD_SCAVENGER_NAME,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BATTLEFIELD_SCAVENGER_EXERT_OP,
                    "p2_b6_01_version": 1,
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
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (exert)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        decision = _extract_str(response, "exert_decision", "choice", "value").strip().lower()
        if decision not in ("exert", BATTLEFIELD_SCAVENGER_OPTION_DECLINE):
            raise SemanticChoiceError(
                f"Illegal exert_decision for {BATTLEFIELD_SCAVENGER_NAME}: {decision!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BattlefieldScavengerExertIntent(
                    actor=actor,
                    source_ref=source_ref,
                    exert=(decision == "exert"),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Battlefield Scavenger — Exert trigger (may discard; if you do, draw)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BattlefieldScavengerLootChoiceHandler:
    operation: str = BATTLEFIELD_SCAVENGER_LOOT_OP
    handler_id: str = BATTLEFIELD_SCAVENGER_LOOT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.exert.may_discard_draw"
    rule_references: tuple[str, ...] = ("603.2", "701.8", "701.43a", "121.1")
    capability_dependencies: tuple[str, ...] = (BATTLEFIELD_SCAVENGER_LOOT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_01_version",
        "_actor",
        "_source_ref",
        "discard_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "hand_count",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.graveyard",
        "players.zones.library",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (loot)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_discard_refs_in_hand(context, actor)

        if "discard_ref" in effect:
            raw_ref = _extract_str(effect, "discard_ref").strip()
            if not raw_ref or raw_ref.lower() == BATTLEFIELD_SCAVENGER_OPTION_DECLINE:
                chosen_ref: str | None = None
            elif raw_ref in legal_refs:
                chosen_ref = raw_ref
            else:
                raise SemanticChoiceError(
                    f"Illegal discard target for {BATTLEFIELD_SCAVENGER_NAME}: {raw_ref!r}"
                )
            intent = BattlefieldScavengerLootIntent(
                actor=actor,
                source_ref=source_ref,
                discard_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
                        "p2_b6_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "discard_ref": chosen_ref or BATTLEFIELD_SCAVENGER_OPTION_DECLINE,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_discard_ref",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = BattlefieldScavengerLootIntent(
                actor=actor,
                source_ref=source_ref,
                discard_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
                        "p2_b6_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "discard_ref": BATTLEFIELD_SCAVENGER_OPTION_DECLINE,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_hand",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{BATTLEFIELD_SCAVENGER_NAME}: you may discard a card. "
                "If you do, draw a card."
            ),
            choice=ObjectChoice(
                field_name="discard_ref",
                zones=("hand",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
                optional=True,
                visibility="actor_private",
                owner_relation="controller",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BATTLEFIELD_SCAVENGER_NAME,
                    "source_ref": source_ref,
                    "hand_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
                    "p2_b6_01_version": 1,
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
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (loot)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_discard_refs_in_hand(context, actor)

        selected = _extract_str_tuple(
            response, "discard_ref", "selected_refs", "refs", "target_refs"
        )
        if not selected or (
            len(selected) == 1
            and selected[0].strip().lower() == BATTLEFIELD_SCAVENGER_OPTION_DECLINE
        ):
            chosen_ref: str | None = None
        elif len(selected) == 1 and selected[0] in legal_refs:
            chosen_ref = selected[0]
        else:
            raise SemanticChoiceError(
                f"Illegal discard selection for {BATTLEFIELD_SCAVENGER_NAME}: {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BattlefieldScavengerLootIntent(
                    actor=actor,
                    source_ref=source_ref,
                    discard_ref=chosen_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_01_CHOICE_HANDLERS = (
    SlimyPiperChoiceHandler(),
    BattlefieldScavengerExertChoiceHandler(),
    BattlefieldScavengerLootChoiceHandler(),
)
