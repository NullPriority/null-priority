"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-202``
(``p2-b5-22``).

1. ``MarvelBoyCounterChoiceHandler`` — Auto-continues to place a +1/+1 counter
   on Marvel Boy, Noh-Varr when another creature its controller controls enters
   or when its controller activates a power-up ability (CR 702.193).
2. ``PantherPounceChoiceHandler`` — Prompts controller for target player and
   target creature (or auto-continues when presupplied) to investigate via
   ``FixedInvestigateSpec(1)``, grant +1/+0 and flying until end of turn, and
   untap the creature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_22_runtime import (
    MARVEL_BOY_CAPABILITY,
    MARVEL_BOY_HANDLER_ID,
    MARVEL_BOY_NAME,
    MARVEL_BOY_OP,
    PANTHER_POUNCE_CAPABILITY,
    PANTHER_POUNCE_HANDLER_ID,
    PANTHER_POUNCE_NAME,
    PANTHER_POUNCE_OP,
    MarvelBoyCounterIntent,
    PantherPounceIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_creatures_for_panther_pounce,
    legal_players_for_panther_pounce,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_str(response: Any, *keys: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in keys:
            if key in response:
                return _extract_optional_str(response[key], *keys)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Marvel Boy, Noh-Varr — triggered +1/+1 counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarvelBoyCounterChoiceHandler:
    operation: str = MARVEL_BOY_OP
    handler_id: str = MARVEL_BOY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.creature_enters_or_power_up_counter"
    rule_references: tuple[str, ...] = ("122.1a", "400.7", "603.2", "702.193")
    capability_dependencies: tuple[str, ...] = (MARVEL_BOY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_22_version",
        "_actor",
        "_source_ref",
        "expected_logical_object_id",
        "trigger_kind",
        "trigger_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "trigger_kind",
    )
    mutation_path: tuple[str, ...] = ("state.cards.counters",)
    replay_fixture: str = "marvel_boy_noh_varr_counter"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_22_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_22_version for {MARVEL_BOY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        expected_lid = effect.get("expected_logical_object_id")
        if expected_lid is None and source_ref:
            src_card = _card_by_object_id_or_ref(context, source_ref)
            if src_card is not None:
                expected_lid = getattr(src_card, "logical_object_id", None)
        trigger_kind = str(effect.get("trigger_kind") or "creature_enters")
        trigger_ref = str(effect.get("trigger_ref") or "") or None
        turn_seq = _current_turn_sequence(context)

        intent = MarvelBoyCounterIntent(
            actor=actor,
            source_ref=source_ref,
            expected_logical_object_id=str(expected_lid) if expected_lid else None,
            trigger_kind=trigger_kind,
            trigger_ref=trigger_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": MARVEL_BOY_OP,
                    "p2_b5_22_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "expected_logical_object_id": str(expected_lid) if expected_lid else None,
                    "trigger_kind": trigger_kind,
                    "trigger_ref": trigger_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="put_plus_one_counter_on_marvel_boy",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        expected_lid = effect.get("expected_logical_object_id")
        trigger_kind = str(effect.get("trigger_kind") or "creature_enters")
        trigger_ref = str(effect.get("trigger_ref") or "") or None
        turn_seq = _current_turn_sequence(context)
        intent = MarvelBoyCounterIntent(
            actor=actor,
            source_ref=source_ref,
            expected_logical_object_id=str(expected_lid) if expected_lid else None,
            trigger_kind=trigger_kind,
            trigger_ref=trigger_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Panther Pounce — investigate, +1/+0, flying until EOT, untap
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PantherPounceChoiceHandler:
    operation: str = PANTHER_POUNCE_OP
    handler_id: str = PANTHER_POUNCE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.investigate_pump_flying_untap"
    rule_references: tuple[str, ...] = (
        "608.2b",
        "613.1f",
        "613.4c",
        "701.17",
        "701.26",
    )
    capability_dependencies: tuple[str, ...] = (
        PANTHER_POUNCE_CAPABILITY,
        "keyword_action.investigate.fixed",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_22_version",
        "_actor",
        "_source_ref",
        "target_player",
        "target_creature_ref",
        "expected_creature_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
        "legal_creatures",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "state.continuous_effects",
        "state.cards.tapped",
    )
    replay_fixture: str = "panther_pounce_investigate_pump"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_22_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_22_version for {PANTHER_POUNCE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_players_for_panther_pounce(context)
        legal_creatures = legal_creatures_for_panther_pounce(context)

        has_player = "target_player" in effect
        has_creature = "target_creature_ref" in effect
        if has_player and has_creature:
            target_player = str(effect.get("target_player") or "") or None
            if target_player is not None and legal_players and target_player not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal player target for {PANTHER_POUNCE_NAME}: {target_player}"
                )
            target_creature_ref = str(effect.get("target_creature_ref") or "") or None
            if (
                target_creature_ref is not None
                and legal_creatures
                and target_creature_ref not in legal_creatures
            ):
                raise SemanticChoiceError(
                    f"Illegal creature target for {PANTHER_POUNCE_NAME}: {target_creature_ref}"
                )
            expected_lid = effect.get("expected_creature_logical_object_id")
            if expected_lid is None and target_creature_ref:
                card = _card_by_object_id_or_ref(context, target_creature_ref)
                if card is not None:
                    expected_lid = getattr(card, "logical_object_id", None)
            intent = PantherPounceIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target_player,
                target_creature_ref=target_creature_ref,
                expected_creature_logical_object_id=(
                    str(expected_lid) if expected_lid else None
                ),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PANTHER_POUNCE_OP,
                        "p2_b5_22_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "target_creature_ref": target_creature_ref,
                        "expected_creature_logical_object_id": (
                            str(expected_lid) if expected_lid else None
                        ),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        if not legal_creatures:
            target_player = (
                str(effect.get("target_player"))
                if effect.get("target_player")
                else (actor if actor in legal_players else (legal_players[0] if legal_players else None))
            )
            intent = PantherPounceIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target_player,
                target_creature_ref=None,
                expected_creature_logical_object_id=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PANTHER_POUNCE_OP,
                        "p2_b5_22_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "target_creature_ref": None,
                        "expected_creature_logical_object_id": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_target",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            request_id=f"{PANTHER_POUNCE_HANDLER_ID}:{source_ref or 'spell'}",
            handler_id=PANTHER_POUNCE_HANDLER_ID,
            actor=actor,
            prompt="Choose a target creature for Panther Pounce.",
            choice=ObjectChoice(
                field="target_creature_ref",
                candidates=legal_creatures,
                minimum=1,
                maximum=1,
            ),
            metadata=FrozenMap(
                {
                    "card_name": PANTHER_POUNCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal_players,
                    "legal_creatures": legal_creatures,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": PANTHER_POUNCE_OP,
                    "p2_b5_22_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_player": (
                        str(effect.get("target_player"))
                        if effect.get("target_player")
                        else (actor if actor in legal_players else (legal_players[0] if legal_players else None))
                    ),
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_players_for_panther_pounce(context)
        legal_creatures = legal_creatures_for_panther_pounce(context)

        target_player = _extract_optional_str(response, "target_player", "player", "seat")
        if target_player is None:
            target_player = str(effect.get("target_player") or "") or None
        if target_player is None:
            target_player = actor if actor in legal_players else (legal_players[0] if legal_players else None)
        if target_player is not None and legal_players and target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal player target for {PANTHER_POUNCE_NAME}: {target_player}"
            )

        target_creature_ref = _extract_optional_str(
            response,
            "target_creature_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        )
        if (
            target_creature_ref is not None
            and legal_creatures
            and target_creature_ref not in legal_creatures
        ):
            raise SemanticChoiceError(
                f"Illegal creature target for {PANTHER_POUNCE_NAME}: {target_creature_ref}"
            )

        expected_lid = None
        if target_creature_ref:
            card = _card_by_object_id_or_ref(context, target_creature_ref)
            if card is not None:
                expected_lid = getattr(card, "logical_object_id", None)

        intent = PantherPounceIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            target_creature_ref=target_creature_ref,
            expected_creature_logical_object_id=(
                str(expected_lid) if expected_lid else None
            ),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_22_CHOICE_HANDLERS: tuple[Any, ...] = (
    MarvelBoyCounterChoiceHandler(),
    PantherPounceChoiceHandler(),
)
