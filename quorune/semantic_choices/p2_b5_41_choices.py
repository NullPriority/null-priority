"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-221``
(``p2-b5-41``).

1. ``SplinterLeoChoiceHandler`` — Modal choice on ETB: ``token_only``,
   ``counters_only``, or ``both`` (when at least 2 distinct players are in game).
2. ``SplinterLeoTokenChoiceHandler`` — Prompts controller to choose target player
   to create a 2/2 red Mutant creature token. When ``then_counters`` is True,
   chains ``SplinterLeoCountersChoiceHandler`` with the chosen player excluded
   (CR 700.2d).
3. ``SplinterLeoCountersChoiceHandler`` — Prompts controller to choose target
   player (excluding any player already targeted by the token mode when both
   modes were chosen) to put a +1/+1 counter on each other creature they control.
4. ``StudyTheClassicsChoiceHandler`` — Prompts controller to choose target
   creature to receive a +1/+1 counter, double its +1/+1 counters, and gain
   life equal to the resulting number of +1/+1 counters.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_41_runtime import (
    SPLINTER_ALL_MODES,
    SPLINTER_LEO_CAPABILITY,
    SPLINTER_LEO_COUNTERS_HANDLER_ID,
    SPLINTER_LEO_COUNTERS_OP,
    SPLINTER_LEO_HANDLER_ID,
    SPLINTER_LEO_NAME,
    SPLINTER_LEO_OP,
    SPLINTER_LEO_TOKEN_HANDLER_ID,
    SPLINTER_LEO_TOKEN_OP,
    SPLINTER_MODE_BOTH,
    SPLINTER_MODE_COUNTERS_ONLY,
    SPLINTER_MODE_TOKEN_ONLY,
    SPLINTER_SINGLE_MODES,
    STUDY_CLASSICS_CAPABILITY,
    STUDY_CLASSICS_HANDLER_ID,
    STUDY_CLASSICS_NAME,
    STUDY_CLASSICS_OP,
    SplinterLeoCountersIntent,
    SplinterLeoTokenIntent,
    StudyTheClassicsIntent,
    _current_turn_sequence,
    legal_creatures_on_battlefield,
    legal_players_in_game,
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


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "option", "target_player", "player"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


def _token_followup(
    *,
    actor: str,
    source_ref: str,
    then_counters: bool,
    turn_sequence: int,
) -> FrozenMap:
    return FrozenMap(
        {
            "op": SPLINTER_LEO_TOKEN_OP,
            "p2_b5_41_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "then_counters": bool(then_counters),
            "turn_sequence": turn_sequence,
        }
    )


def _counters_followup(
    *,
    actor: str,
    source_ref: str,
    excluded_players: tuple[str, ...],
    turn_sequence: int,
) -> FrozenMap:
    return FrozenMap(
        {
            "op": SPLINTER_LEO_COUNTERS_OP,
            "p2_b5_41_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "excluded_players": tuple(excluded_players),
            "turn_sequence": turn_sequence,
        }
    )


# ---------------------------------------------------------------------------
# 1. Splinter & Leo, Father & Son — modal ETB choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SplinterLeoChoiceHandler:
    operation: str = SPLINTER_LEO_OP
    handler_id: str = SPLINTER_LEO_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_distinct_players"
    rule_references: tuple[str, ...] = ("603.1", "603.3", "608.2b", "700.2", "700.2d")
    capability_dependencies: tuple[str, ...] = (SPLINTER_LEO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "splinter_leo_modal"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        if not players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_players",
                    prepend_effects=(),
                ),
            )
        legal_modes = SPLINTER_ALL_MODES if len(players) >= 2 else SPLINTER_SINGLE_MODES
        continuation = FrozenMap(
            {
                "op": SPLINTER_LEO_OP,
                "p2_b5_41_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{SPLINTER_LEO_NAME}: choose one or both modes (each mode must target a different player).",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPLINTER_LEO_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": legal_modes,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        legal_modes = set(SPLINTER_ALL_MODES if len(players) >= 2 else SPLINTER_SINGLE_MODES)

        mode = _extract_scalar_value(response, "mode")
        if mode not in legal_modes:
            raise SemanticChoiceError(f"{SPLINTER_LEO_NAME}: invalid mode {mode!r}")

        if mode == SPLINTER_MODE_TOKEN_ONLY:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    _token_followup(
                        actor=actor,
                        source_ref=source_ref,
                        then_counters=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        if mode == SPLINTER_MODE_COUNTERS_ONLY:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    _counters_followup(
                        actor=actor,
                        source_ref=source_ref,
                        excluded_players=(),
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        # both: pick token target first, then chain counters target excluding it
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                _token_followup(
                    actor=actor,
                    source_ref=source_ref,
                    then_counters=True,
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Splinter & Leo mode 1 — target player creates a 2/2 red Mutant token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SplinterLeoTokenChoiceHandler:
    operation: str = SPLINTER_LEO_TOKEN_OP
    handler_id: str = SPLINTER_LEO_TOKEN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_distinct_players"
    rule_references: tuple[str, ...] = ("111.2", "608.2b", "700.2d")
    capability_dependencies: tuple[str, ...] = (SPLINTER_LEO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "then_counters",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "splinter_leo_token_target"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        then_counters = bool(effect.get("then_counters", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_players_for_token",
                    prepend_effects=(),
                ),
            )
        continuation = _token_followup(
            actor=actor,
            source_ref=source_ref,
            then_counters=then_counters,
            turn_sequence=turn_seq,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target player to create a 2/2 red Mutant creature token ({SPLINTER_LEO_NAME}).",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPLINTER_LEO_NAME,
                    "mode": "token",
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal,
                    "then_counters": then_counters,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        then_counters = bool(effect.get("then_counters", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        target_player = _extract_scalar_value(response, "target_player")
        if target_player not in legal:
            raise SemanticChoiceError(
                f"{SPLINTER_LEO_NAME}: illegal token target player {target_player!r}"
            )
        intent = SplinterLeoTokenIntent(
            source_ref=source_ref,
            controller=actor,
            target_player=target_player,
            turn_sequence=turn_seq,
        )
        prepend: tuple[FrozenMap, ...] = ()
        if then_counters:
            prepend = (
                _counters_followup(
                    actor=actor,
                    source_ref=source_ref,
                    excluded_players=(target_player,),
                    turn_sequence=turn_seq,
                ),
            )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


# ---------------------------------------------------------------------------
# 3. Splinter & Leo mode 2 — put a +1/+1 counter on each other creature target player controls
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SplinterLeoCountersChoiceHandler:
    operation: str = SPLINTER_LEO_COUNTERS_OP
    handler_id: str = SPLINTER_LEO_COUNTERS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_distinct_players"
    rule_references: tuple[str, ...] = ("122.1a", "608.2b", "700.2d")
    capability_dependencies: tuple[str, ...] = (SPLINTER_LEO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "excluded_players",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players", "players.zones.battlefield")
    replay_fixture: str = "splinter_leo_counters_target"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_legal = (
            tuple(effect.get("legal_players"))
            if "legal_players" in effect
            else legal_players_in_game(context, excluded_players=excluded)
        )
        legal = tuple(s for s in raw_legal if s not in excluded)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_distinct_legal_players_for_counters",
                    prepend_effects=(),
                ),
            )
        continuation = _counters_followup(
            actor=actor,
            source_ref=source_ref,
            excluded_players=excluded,
            turn_sequence=turn_seq,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a different target player to put a +1/+1 counter on each other creature they control ({SPLINTER_LEO_NAME}).",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPLINTER_LEO_NAME,
                    "mode": "counters",
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal,
                    "excluded_players": excluded,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_legal = (
            tuple(effect.get("legal_players"))
            if "legal_players" in effect
            else legal_players_in_game(context, excluded_players=excluded)
        )
        legal = {s for s in raw_legal if s not in excluded}
        target_player = _extract_scalar_value(response, "target_player")
        if target_player in excluded:
            raise SemanticChoiceError(
                f"{SPLINTER_LEO_NAME}: each mode must target a different player (got {target_player!r})"
            )
        if target_player not in legal:
            raise SemanticChoiceError(
                f"{SPLINTER_LEO_NAME}: illegal counters target player {target_player!r}"
            )
        intent = SplinterLeoCountersIntent(
            source_ref=source_ref,
            controller=actor,
            target_player=target_player,
            excluded_players=excluded,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Study the Classics — +1/+1 counter, double counters, gain life equal to count
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StudyTheClassicsChoiceHandler:
    operation: str = STUDY_CLASSICS_OP
    handler_id: str = STUDY_CLASSICS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_double_gain_life"
    rule_references: tuple[str, ...] = ("119.3", "122.1a", "608.2b", "701.10e")
    capability_dependencies: tuple[str, ...] = (STUDY_CLASSICS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "study_the_classics_target"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {STUDY_CLASSICS_NAME}"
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
                "op": STUDY_CLASSICS_OP,
                "p2_b5_41_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {STUDY_CLASSICS_NAME}.",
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
                    "card_name": STUDY_CLASSICS_NAME,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {STUDY_CLASSICS_NAME}"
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
                f"{STUDY_CLASSICS_NAME}: illegal target creature {target_ref!r}"
            )
        intent = StudyTheClassicsIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_41_CHOICE_HANDLERS = (
    SplinterLeoChoiceHandler(),
    SplinterLeoTokenChoiceHandler(),
    SplinterLeoCountersChoiceHandler(),
    StudyTheClassicsChoiceHandler(),
)
