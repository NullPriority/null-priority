"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-220``
(``p2-b5-40``).

1. ``ManholeMissileChoiceHandler`` — Prompts controller to choose target
   creature for 3 damage; prepends optional tuck-and-draw follow-up effect.
2. ``ManholeMissileTuckChoiceHandler`` — Optional choice to put a card from
   hand on the bottom of library; if done, draws a card.
3. ``MikeyMonaEtbChoiceHandler`` — Modal choice: ``counters``, ``regrow``, or
   ``both`` (only when at least 2 in-game players exist).
4. ``MikeyMonaCountersChoiceHandler`` — Prompts controller to choose target
   player for mode 1 (excluding any player already targeted by another mode).
5. ``MikeyMonaCountersPickChoiceHandler`` — Prompts target player to choose a
   creature they control to receive two +1/+1 counters.
6. ``MikeyMonaRegrowChoiceHandler`` — Prompts controller to choose target
   player for mode 2 (excluding any player already targeted by another mode).
7. ``MikeyMonaRegrowPickChoiceHandler`` — Prompts target player to choose a
   creature or land card from their graveyard to return to their hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_40_runtime import (
    MANHOLE_MISSILE_CAPABILITY,
    MANHOLE_MISSILE_DAMAGE,
    MANHOLE_MISSILE_HANDLER_ID,
    MANHOLE_MISSILE_NAME,
    MANHOLE_MISSILE_OP,
    MANHOLE_MISSILE_TUCK_HANDLER_ID,
    MANHOLE_MISSILE_TUCK_OP,
    MIKEY_MONA_ALL_MODES,
    MIKEY_MONA_CAPABILITY,
    MIKEY_MONA_COUNTER_COUNT,
    MIKEY_MONA_COUNTERS_HANDLER_ID,
    MIKEY_MONA_COUNTERS_OP,
    MIKEY_MONA_COUNTERS_PICK_HANDLER_ID,
    MIKEY_MONA_COUNTERS_PICK_OP,
    MIKEY_MONA_ETB_HANDLER_ID,
    MIKEY_MONA_ETB_OP,
    MIKEY_MONA_MODE_BOTH,
    MIKEY_MONA_MODE_COUNTERS,
    MIKEY_MONA_MODE_REGROW,
    MIKEY_MONA_NAME,
    MIKEY_MONA_REGROW_HANDLER_ID,
    MIKEY_MONA_REGROW_OP,
    MIKEY_MONA_REGROW_PICK_HANDLER_ID,
    MIKEY_MONA_REGROW_PICK_OP,
    MIKEY_MONA_SINGLE_MODES,
    ManholeMissileDamageIntent,
    ManholeMissileTuckDrawIntent,
    MikeyMonaCountersIntent,
    MikeyMonaRegrowIntent,
    _current_turn_sequence,
    legal_creatures_controlled_by,
    legal_creatures_on_battlefield,
    legal_graveyard_creature_or_land_refs,
    legal_hand_card_refs,
    legal_in_game_players,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        if len(response) == 0:
            return ""
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "card_ref",
            "creature_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
    if isinstance(response, Mapping):
        if response.get("decline"):
            return ""
        for key in (field_name, "card_ref", "object_ref", "selected_ref", "selected_refs", "refs"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported optional-ref response: {type(response).__name__}")


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "option", "target_player"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Manhole Missile — 3 damage to target creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ManholeMissileChoiceHandler:
    operation: str = MANHOLE_MISSILE_OP
    handler_id: str = MANHOLE_MISSILE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_optional_tuck_draw"
    rule_references: tuple[str, ...] = ("120.3", "121.1", "608.2", "608.2b", "701.8")
    capability_dependencies: tuple[str, ...] = (MANHOLE_MISSILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "damage",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
    )
    replay_fixture: str = "manhole_missile_damage"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        damage = int(effect.get("damage", MANHOLE_MISSILE_DAMAGE))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )

        continuation = FrozenMap(
            {
                "op": MANHOLE_MISSILE_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "damage": damage,
                "turn_sequence": turn_seq,
            }
        )

        if not legal:
            intent = ManholeMissileDamageIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                damage=damage,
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
            prompt=f"Choose target creature for {MANHOLE_MISSILE_NAME} ({damage} damage).",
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
                    "card_name": MANHOLE_MISSILE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "damage": damage,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        damage = int(effect.get("damage", MANHOLE_MISSILE_DAMAGE))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(f"{MANHOLE_MISSILE_NAME}: illegal target creature {target_ref!r}")

        intent = ManholeMissileDamageIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            damage=damage,
            turn_sequence=turn_seq,
        )
        followup = FrozenMap(
            {
                "op": MANHOLE_MISSILE_TUCK_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "target_ref": target_ref,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 2. Manhole Missile — optional tuck card from hand to bottom, then draw 1
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ManholeMissileTuckChoiceHandler:
    operation: str = MANHOLE_MISSILE_TUCK_OP
    handler_id: str = MANHOLE_MISSILE_TUCK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_optional_tuck_draw"
    rule_references: tuple[str, ...] = ("121.1", "608.2", "608.2b", "701.8")
    capability_dependencies: tuple[str, ...] = (MANHOLE_MISSILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.hand", "players.zones.library")
    replay_fixture: str = "manhole_missile_tuck_draw"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        if effect.get("damage_fizzled"):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="target_fizzled_skip_tuck_draw",
                    prepend_effects=(),
                ),
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_card_in_hand_to_tuck",
                    prepend_effects=(),
                ),
            )

        continuation = FrozenMap(
            {
                "op": MANHOLE_MISSILE_TUCK_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "target_ref": target_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MANHOLE_MISSILE_NAME}: you may put a card from your hand on the bottom of your library. If you do, draw a card.",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("hand",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MANHOLE_MISSILE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                    "optional": True,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref and card_ref not in legal:
            raise SemanticChoiceError(f"{MANHOLE_MISSILE_NAME}: illegal hand card {card_ref!r}")
        intent = ManholeMissileTuckDrawIntent(
            source_ref=source_ref,
            controller=actor,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Mikey & Mona, Mutant Sitters — ETB modal choice (one or both)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MikeyMonaEtbChoiceHandler:
    operation: str = MIKEY_MONA_ETB_OP
    handler_id: str = MIKEY_MONA_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("603.2", "700.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "mikey_mona_etb_modal"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context)
        )
        if not players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(reason="no_in_game_players", prepend_effects=()),
            )
        modes = MIKEY_MONA_ALL_MODES if len(players) >= 2 else MIKEY_MONA_SINGLE_MODES
        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_ETB_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: choose one or both modes (each mode must target a different player).",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": modes,
                    "legal_players": players,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context)
        )
        allowed = MIKEY_MONA_ALL_MODES if len(players) >= 2 else MIKEY_MONA_SINGLE_MODES
        mode = _extract_scalar_value(response, "mode")
        if mode not in allowed:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: invalid mode {mode!r}")

        if mode == MIKEY_MONA_MODE_COUNTERS:
            followup = FrozenMap(
                {
                    "op": MIKEY_MONA_COUNTERS_OP,
                    "p2_b5_40_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "counter_count": MIKEY_MONA_COUNTER_COUNT,
                    "excluded_players": (),
                    "chain_regrow": False,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        if mode == MIKEY_MONA_MODE_REGROW:
            followup = FrozenMap(
                {
                    "op": MIKEY_MONA_REGROW_OP,
                    "p2_b5_40_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "excluded_players": (),
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        # mode == "both": chain regrow AFTER counters target player is chosen so
        # the second mode explicitly excludes the first mode's target player.
        followup = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "counter_count": MIKEY_MONA_COUNTER_COUNT,
                "excluded_players": (),
                "chain_regrow": True,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 4. Mikey & Mona mode 1 — choose target player, then they pick a creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MikeyMonaCountersChoiceHandler:
    operation: str = MIKEY_MONA_COUNTERS_OP
    handler_id: str = MIKEY_MONA_COUNTERS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("122.1a", "608.2", "700.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "counter_count",
        "excluded_players",
        "chain_regrow",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "mikey_mona_counters_player"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        chain_regrow = bool(effect.get("chain_regrow", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        if not legal_players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(reason="no_legal_target_player", prepend_effects=()),
            )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "counter_count": counter_count,
                "excluded_players": excluded,
                "chain_regrow": chain_regrow,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: choose target player to put two +1/+1 counters on a creature they control.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_COUNTERS,
                    "source_ref": source_ref,
                    "controller": actor,
                    "excluded_players": excluded,
                    "legal_players": legal_players,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        chain_regrow = bool(effect.get("chain_regrow", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = set(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        target_player = _extract_scalar_value(response, "target_player")
        if target_player not in legal_players:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal target player {target_player!r}")

        pick_effect = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": actor,
                "target_player": target_player,
                "counter_count": counter_count,
                "turn_sequence": turn_seq,
            }
        )
        followups: list[FrozenMap] = [pick_effect]
        if chain_regrow:
            regrow_effect = FrozenMap(
                {
                    "op": MIKEY_MONA_REGROW_OP,
                    "p2_b5_40_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "excluded_players": tuple(sorted({*excluded, target_player})),
                    "turn_sequence": turn_seq,
                }
            )
            followups.append(regrow_effect)
        return SemanticChoiceCompletion(intents=(), prepend_effects=tuple(followups))


@dataclass(frozen=True, slots=True)
class MikeyMonaCountersPickChoiceHandler:
    operation: str = MIKEY_MONA_COUNTERS_PICK_OP
    handler_id: str = MIKEY_MONA_COUNTERS_PICK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("122.1a", "608.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "controller",
        "target_player",
        "counter_count",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "mikey_mona_counters_pick"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_controlled_by(context, target_player)
        )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": controller,
                "target_player": target_player,
                "counter_count": counter_count,
                "turn_sequence": turn_seq,
            }
        )
        if not legal:
            intent = MikeyMonaCountersIntent(
                source_ref=source_ref,
                controller=controller,
                target_player=target_player,
                creature_ref="",
                counter_count=counter_count,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="target_player_controls_no_creatures",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: {target_player}, choose a creature you control to put two +1/+1 counters on it.",
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_COUNTERS,
                    "source_ref": source_ref,
                    "controller": controller,
                    "target_player": target_player,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_controlled_by(context, target_player)
        )

        creature_ref = _extract_single_ref(response, "creature_ref")
        if creature_ref not in legal:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal creature {creature_ref!r} for {target_player}")
        intent = MikeyMonaCountersIntent(
            source_ref=source_ref,
            controller=controller,
            target_player=target_player,
            creature_ref=creature_ref,
            counter_count=counter_count,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Mikey & Mona mode 2 — choose target player, then they regrow a creature/land
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MikeyMonaRegrowChoiceHandler:
    operation: str = MIKEY_MONA_REGROW_OP
    handler_id: str = MIKEY_MONA_REGROW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("400.7", "608.2", "700.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "excluded_players",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "mikey_mona_regrow_player"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        if not legal_players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(reason="no_legal_target_player", prepend_effects=()),
            )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_REGROW_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "excluded_players": excluded,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: choose target player to return a creature or land card from their graveyard to their hand.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_REGROW,
                    "source_ref": source_ref,
                    "controller": actor,
                    "excluded_players": excluded,
                    "legal_players": legal_players,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = set(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        target_player = _extract_scalar_value(response, "target_player")
        if target_player not in legal_players:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal target player {target_player!r}")

        pick_effect = FrozenMap(
            {
                "op": MIKEY_MONA_REGROW_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": actor,
                "target_player": target_player,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(pick_effect,))


@dataclass(frozen=True, slots=True)
class MikeyMonaRegrowPickChoiceHandler:
    operation: str = MIKEY_MONA_REGROW_PICK_OP
    handler_id: str = MIKEY_MONA_REGROW_PICK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("400.7", "608.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "controller",
        "target_player",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.graveyard", "players.zones.hand")
    replay_fixture: str = "mikey_mona_regrow_pick"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_graveyard_refs")
            if "legal_graveyard_refs" in effect
            else legal_graveyard_creature_or_land_refs(context, target_player)
        )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_REGROW_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": controller,
                "target_player": target_player,
                "turn_sequence": turn_seq,
            }
        )
        if not legal:
            intent = MikeyMonaRegrowIntent(
                source_ref=source_ref,
                controller=controller,
                target_player=target_player,
                card_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="target_player_no_creature_or_land_in_graveyard",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: {target_player}, choose a creature or land card from your graveyard to return to your hand.",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_REGROW,
                    "source_ref": source_ref,
                    "controller": controller,
                    "target_player": target_player,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_graveyard_refs")
            if "legal_graveyard_refs" in effect
            else legal_graveyard_creature_or_land_refs(context, target_player)
        )

        card_ref = _extract_single_ref(response, "card_ref")
        if card_ref not in legal:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal graveyard card {card_ref!r} for {target_player}")
        intent = MikeyMonaRegrowIntent(
            source_ref=source_ref,
            controller=controller,
            target_player=target_player,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_40_CHOICE_HANDLERS = (
    ManholeMissileChoiceHandler(),
    ManholeMissileTuckChoiceHandler(),
    MikeyMonaEtbChoiceHandler(),
    MikeyMonaCountersChoiceHandler(),
    MikeyMonaCountersPickChoiceHandler(),
    MikeyMonaRegrowChoiceHandler(),
    MikeyMonaRegrowPickChoiceHandler(),
)
