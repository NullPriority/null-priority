"""Consolidated P2 Stage B choices module: tokens_counters_02_choices.

Bundles: p2_b5_38_choices, p2_b6_49_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_casey_donatello_runtime import (
    CASEY_RAPH_CAPABILITY,
    CASEY_RAPH_EXILE_TOP_HANDLER_ID,
    CASEY_RAPH_EXILE_TOP_OP,
    CASEY_RAPH_HANDLER_ID,
    CASEY_RAPH_MODE_EXILE_TOP,
    CASEY_RAPH_MODE_TREASURES,
    CASEY_RAPH_MODES,
    CASEY_RAPH_NAME,
    CASEY_RAPH_OP,
    CASEY_RAPH_TREASURES_HANDLER_ID,
    CASEY_RAPH_TREASURES_OP,
    DONATELLO_CAPABILITY,
    DONATELLO_HANDLER_ID,
    DONATELLO_MAX_CREATURES,
    DONATELLO_MAX_PLAYERS,
    DONATELLO_NAME,
    DONATELLO_OP,
    CaseyRaphExileTopIntent,
    CaseyRaphHotheadsIntent,
    CaseyRaphTreasuresIntent,
    DonatelloScienceLessonIntent,
    _current_turn_sequence,
    legal_target_creatures,
    legal_target_players,
    validate_casey_raph_modes_and_targets,
    validate_donatello_targets,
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
from ..semantic_runtime.tokens_counters_05_runtime import (
    LEGAL_LIBRARY_POSITIONS,
    MULTIPLE_CHOICE_BOUNCE_CREATURE_HANDLER_ID,
    MULTIPLE_CHOICE_BOUNCE_CREATURE_OP,
    MULTIPLE_CHOICE_BOUNCE_PLAYER_HANDLER_ID,
    MULTIPLE_CHOICE_BOUNCE_PLAYER_OP,
    MULTIPLE_CHOICE_CAPABILITY,
    MULTIPLE_CHOICE_HANDLER_ID,
    MULTIPLE_CHOICE_NAME,
    MULTIPLE_CHOICE_OP,
    MULTIPLE_CHOICE_TOKEN_HANDLER_ID,
    MULTIPLE_CHOICE_TOKEN_OP,
    NOT_FORGOTTEN_CAPABILITY,
    NOT_FORGOTTEN_HANDLER_ID,
    NOT_FORGOTTEN_NAME,
    NOT_FORGOTTEN_OP,
    NOT_FORGOTTEN_POSITION_HANDLER_ID,
    NOT_FORGOTTEN_POSITION_OP,
    OPTION_DECLINE,
    MultipleChoiceBounceIntent,
    MultipleChoiceScryDrawIntent,
    MultipleChoiceTokenIntent,
    NotForgottenIntent,
    _coerce_x_value,
    legal_controlled_battlefield_creatures,
    legal_graveyard_cards,
    legal_in_game_players,
    multiple_choice_modes,
    player_has_library_cards,
)


# === p2_b5_38_choices ===
def _extract_str_tuple(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                return _extract_str_tuple(response[key], *field_names)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_optional_str(response: Any, *field_names: str) -> str | None:
    vals = _extract_str_tuple(response, *field_names)
    return vals[0] if vals else None


def _casey_raph_followup(
    *,
    op: str,
    actor: str,
    source_ref: str,
    target_player: str | None = None,
    excluded_player: str | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": op,
        "p2_b5_38_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
    }
    if target_player is not None:
        followup["target_player"] = target_player
    if excluded_player is not None:
        followup["excluded_player"] = excluded_player
    return followup


# ---------------------------------------------------------------------------
# 1. Casey & Raph, Hotheads — modal choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CaseyRaphHotheadsChoiceHandler:
    operation: str = CASEY_RAPH_OP
    handler_id: str = CASEY_RAPH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.modal_distinct_player"
    rule_references: tuple[str, ...] = ("115.1", "400.7", "603.2", "608.2", "700.2")
    capability_dependencies: tuple[str, ...] = (CASEY_RAPH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_38_version",
        "_actor",
        "_source_ref",
        "modes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = ("state.events",)
    replay_fixture: str = "casey_raph_hotheads_modal_choice"

    def _build_followups(
        self,
        *,
        actor: str,
        source_ref: str,
        modes: tuple[str, ...],
        exile_target: str | None,
        treasure_target: str | None,
    ) -> tuple[dict[str, Any], ...]:
        followups: list[dict[str, Any]] = []
        if CASEY_RAPH_MODE_EXILE_TOP in modes:
            followups.append(
                _casey_raph_followup(
                    op=CASEY_RAPH_EXILE_TOP_OP,
                    actor=actor,
                    source_ref=source_ref,
                    target_player=exile_target,
                    excluded_player=(
                        treasure_target
                        if CASEY_RAPH_MODE_TREASURES in modes
                        else None
                    ),
                )
            )
        if CASEY_RAPH_MODE_TREASURES in modes:
            followups.append(
                _casey_raph_followup(
                    op=CASEY_RAPH_TREASURES_OP,
                    actor=actor,
                    source_ref=source_ref,
                    target_player=treasure_target,
                    excluded_player=(
                        exile_target
                        if CASEY_RAPH_MODE_EXILE_TOP in modes
                        else None
                    ),
                )
            )
        return tuple(followups)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {CASEY_RAPH_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        players = legal_target_players(context)

        if "modes" in effect:
            modes = _extract_str_tuple(effect.get("modes"), "modes")
            exile_target = _extract_optional_str(effect.get("exile_target"), "exile_target")
            treasure_target = _extract_optional_str(effect.get("treasure_target"), "treasure_target")
            ok, reason = validate_casey_raph_modes_and_targets(
                context, modes, exile_target, treasure_target
            )
            if not ok:
                raise SemanticChoiceError(reason)
            if len(modes) == 2 and len(players) < 2:
                raise SemanticChoiceError(
                    f"Choosing both modes of {CASEY_RAPH_NAME} requires two different players"
                )
            followups = self._build_followups(
                actor=actor,
                source_ref=source_ref,
                modes=modes,
                exile_target=exile_target,
                treasure_target=treasure_target,
            )
            intent = CaseyRaphHotheadsIntent(
                actor=actor,
                source_ref=source_ref,
                modes=modes,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CASEY_RAPH_OP,
                        "p2_b5_38_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "modes": modes,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_modes",
                    prepend_effects=followups,
                ),
            )

        legal_modes = (
            CASEY_RAPH_MODES
            if len(players) >= 2
            else (CASEY_RAPH_MODE_EXILE_TOP, CASEY_RAPH_MODE_TREASURES)
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose one or both modes for {CASEY_RAPH_NAME} "
                f"(each mode must target a different player)."
            ),
            choice=ScalarChoice(
                field_name="modes",
                legal_values=legal_modes,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CASEY_RAPH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": legal_modes,
                    "legal_players": players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CASEY_RAPH_OP,
                    "p2_b5_38_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {CASEY_RAPH_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        modes = _extract_str_tuple(response, "modes", "mode", "value")
        exile_target = (
            _extract_optional_str(response, "exile_target")
            if isinstance(response, Mapping)
            else None
        )
        treasure_target = (
            _extract_optional_str(response, "treasure_target")
            if isinstance(response, Mapping)
            else None
        )
        ok, reason = validate_casey_raph_modes_and_targets(
            context, modes, exile_target, treasure_target
        )
        if not ok:
            raise SemanticChoiceError(reason)
        if len(modes) == 2 and len(legal_target_players(context)) < 2:
            raise SemanticChoiceError(
                f"Choosing both modes of {CASEY_RAPH_NAME} requires two different players"
            )
        followups = self._build_followups(
            actor=actor,
            source_ref=source_ref,
            modes=modes,
            exile_target=exile_target,
            treasure_target=treasure_target,
        )
        intent = CaseyRaphHotheadsIntent(
            actor=actor,
            source_ref=source_ref,
            modes=modes,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=followups)


# ---------------------------------------------------------------------------
# 2. Casey & Raph — Mode 1: exile top card, impulse play free
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CaseyRaphExileTopChoiceHandler:
    operation: str = CASEY_RAPH_EXILE_TOP_OP
    handler_id: str = CASEY_RAPH_EXILE_TOP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.exile_top_impulse_free"
    rule_references: tuple[str, ...] = ("400.7", "406.3", "608.2")
    capability_dependencies: tuple[str, ...] = (CASEY_RAPH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_38_version",
        "_actor",
        "_source_ref",
        "target_player",
        "excluded_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.exile",
        "players.stats",
    )
    replay_fixture: str = "casey_raph_hotheads_exile_top"

    def _eligible_players(self, effect: Mapping[str, Any], context: Any) -> tuple[str, ...]:
        excluded = _extract_optional_str(effect.get("excluded_player"), "excluded_player")
        return tuple(p for p in legal_target_players(context) if p != excluded)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {CASEY_RAPH_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        eligible = self._eligible_players(effect, context)

        if "target_player" in effect and effect.get("target_player") is not None:
            target = str(effect.get("target_player"))
            if target not in eligible:
                raise SemanticChoiceError(
                    f"Illegal exile target player for {CASEY_RAPH_NAME}: {target}"
                )
            intent = CaseyRaphExileTopIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CASEY_RAPH_EXILE_TOP_OP,
                        "p2_b5_38_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_player",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a target player for {CASEY_RAPH_NAME} (exile top card, play free until next end step).",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=eligible,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CASEY_RAPH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": eligible,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CASEY_RAPH_EXILE_TOP_OP,
                    "p2_b5_38_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "excluded_player": effect.get("excluded_player"),
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {CASEY_RAPH_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        eligible = self._eligible_players(effect, context)
        target = _extract_optional_str(response, "target_player", "player", "value")
        if not target or target not in eligible:
            raise SemanticChoiceError(
                f"Illegal exile target player for {CASEY_RAPH_NAME}: {target}"
            )
        intent = CaseyRaphExileTopIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Casey & Raph — Mode 2: create two Treasure tokens
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CaseyRaphTreasuresChoiceHandler:
    operation: str = CASEY_RAPH_TREASURES_OP
    handler_id: str = CASEY_RAPH_TREASURES_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.create_treasures"
    rule_references: tuple[str, ...] = ("111.10a", "608.2")
    capability_dependencies: tuple[str, ...] = (CASEY_RAPH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_38_version",
        "_actor",
        "_source_ref",
        "target_player",
        "excluded_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = ("players.zones.battlefield", "state.cards")
    replay_fixture: str = "casey_raph_hotheads_treasures"

    def _eligible_players(self, effect: Mapping[str, Any], context: Any) -> tuple[str, ...]:
        excluded = _extract_optional_str(effect.get("excluded_player"), "excluded_player")
        return tuple(p for p in legal_target_players(context) if p != excluded)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {CASEY_RAPH_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        eligible = self._eligible_players(effect, context)

        if "target_player" in effect and effect.get("target_player") is not None:
            target = str(effect.get("target_player"))
            if target not in eligible:
                raise SemanticChoiceError(
                    f"Illegal Treasure target player for {CASEY_RAPH_NAME}: {target}"
                )
            intent = CaseyRaphTreasuresIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CASEY_RAPH_TREASURES_OP,
                        "p2_b5_38_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_player",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a target player for {CASEY_RAPH_NAME} (create two Treasure tokens).",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=eligible,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CASEY_RAPH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": eligible,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CASEY_RAPH_TREASURES_OP,
                    "p2_b5_38_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "excluded_player": effect.get("excluded_player"),
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {CASEY_RAPH_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        eligible = self._eligible_players(effect, context)
        target = _extract_optional_str(response, "target_player", "player", "value")
        if not target or target not in eligible:
            raise SemanticChoiceError(
                f"Illegal Treasure target player for {CASEY_RAPH_NAME}: {target}"
            )
        intent = CaseyRaphTreasuresIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Donatello's Science Lesson — tap up to 2 creatures, up to 2 players draw
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DonatelloScienceLessonChoiceHandler:
    operation: str = DONATELLO_OP
    handler_id: str = DONATELLO_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tap_creatures_players_draw"
    rule_references: tuple[str, ...] = ("115.1", "121.1", "608.2b", "701.21a")
    capability_dependencies: tuple[str, ...] = (DONATELLO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_38_version",
        "_actor",
        "_source_ref",
        "creature_refs",
        "target_players",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_creatures",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards.tapped",
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "donatello_science_lesson_tap_and_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {DONATELLO_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "creature_refs" in effect and "target_players" in effect:
            creature_refs = _extract_str_tuple(effect.get("creature_refs"), "creature_refs")
            target_players = _extract_str_tuple(effect.get("target_players"), "target_players")
            ok, reason = validate_donatello_targets(context, creature_refs, target_players)
            if not ok:
                raise SemanticChoiceError(reason)
            intent = DonatelloScienceLessonIntent(
                actor=actor,
                source_ref=source_ref,
                creature_refs=creature_refs,
                target_players=target_players,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DONATELLO_OP,
                        "p2_b5_38_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "creature_refs": creature_refs,
                        "target_players": target_players,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        creatures = legal_target_creatures(context)
        players = legal_target_players(context)
        request = SemanticChoiceRequest(
            prompt=(
                f"For {DONATELLO_NAME}, tap up to {DONATELLO_MAX_CREATURES} target creatures "
                f"and choose up to {DONATELLO_MAX_PLAYERS} target players to each draw a card."
            ),
            choice=ObjectChoice(
                field_name="creature_refs",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=0,
                maximum=min(DONATELLO_MAX_CREATURES, len(creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DONATELLO_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_creatures": creatures,
                    "legal_players": players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DONATELLO_OP,
                    "p2_b5_38_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_38_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_38_version for {DONATELLO_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        creature_refs = _extract_str_tuple(response, "creature_refs", "creatures", "target_refs")
        target_players = (
            _extract_str_tuple(response, "target_players", "players")
            if isinstance(response, Mapping)
            else ()
        )
        ok, reason = validate_donatello_targets(context, creature_refs, target_players)
        if not ok:
            raise SemanticChoiceError(reason)
        intent = DonatelloScienceLessonIntent(
            actor=actor,
            source_ref=source_ref,
            creature_refs=creature_refs,
            target_players=target_players,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_38_CHOICE_HANDLERS = (
    CaseyRaphHotheadsChoiceHandler(),
    CaseyRaphExileTopChoiceHandler(),
    CaseyRaphTreasuresChoiceHandler(),
    DonatelloScienceLessonChoiceHandler(),
)


# === p2_b6_49_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


def _bounce_player_preparation(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    effect: Mapping[str, Any],
    *,
    also_create_token: bool,
) -> SemanticChoicePreparation:
    legal_values = (*legal_in_game_players(host_or_query), OPTION_DECLINE)
    continuation = dict(effect)
    continuation["controller"] = controller
    continuation["source_ref"] = source_ref
    continuation["also_create_token"] = bool(also_create_token)
    request = SemanticChoiceRequest(
        prompt=f"{MULTIPLE_CHOICE_NAME}: You may choose a player to return a creature they control to its owner's hand.",
        choice=ScalarChoice(
            field_name="chosen_player",
            legal_values=legal_values,
        ),
        public_context=FrozenMap(
            {
                "card_name": MULTIPLE_CHOICE_NAME,
                "capability": MULTIPLE_CHOICE_CAPABILITY,
                "controller": controller,
                "source_ref": source_ref,
                "step": "choose_player",
                "also_create_token": bool(also_create_token),
            }
        ),
    )
    return SemanticChoicePreparation(
        request=request,
        continuation_effect=FrozenMap(continuation),
    )


def _bounce_player_completion(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    request: SemanticChoiceRequest,
    response: Any,
    *,
    also_create_token: bool,
) -> SemanticChoiceCompletion:
    chosen_player = _extract_single_value(response, "chosen_player")
    if chosen_player not in request.choice.legal_values:
        raise SemanticChoiceError(
            f"Illegal player choice for {MULTIPLE_CHOICE_NAME}: {chosen_player!r}"
        )
    intents: list[Any] = []
    prepend: list[FrozenMap] = []
    if chosen_player == OPTION_DECLINE:
        intents.append(
            MultipleChoiceBounceIntent(
                controller=controller,
                source_ref=source_ref,
                chosen_player="",
                target_ref=None,
                declined=True,
            )
        )
        if also_create_token:
            intents.append(
                MultipleChoiceTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                )
            )
        return SemanticChoiceCompletion(intents=tuple(intents))

    creatures = legal_controlled_battlefield_creatures(host_or_query, chosen_player)
    if creatures:
        prepend.append(
            FrozenMap(
                {
                    "op": MULTIPLE_CHOICE_BOUNCE_CREATURE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "chosen_player": chosen_player,
                    "also_create_token": bool(also_create_token),
                }
            )
        )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=tuple(prepend),
        )

    intents.append(
        MultipleChoiceBounceIntent(
            controller=controller,
            source_ref=source_ref,
            chosen_player=chosen_player,
            target_ref=None,
            declined=False,
        )
    )
    if also_create_token:
        intents.append(
            MultipleChoiceTokenIntent(
                controller=controller,
                source_ref=source_ref,
            )
        )
    return SemanticChoiceCompletion(intents=tuple(intents))


@dataclass(frozen=True)
class MultipleChoiceChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 111.1",
        "CR 121.1",
        "CR 400.7",
        "CR 608.2",
        "CR 701.18",
    )
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _coerce_x_value(item, effect)
        do_scry_draw, do_bounce, do_token = multiple_choice_modes(x_value)

        if not (do_scry_draw or do_bounce or do_token):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="multiple_choice_x_zero"),
                continuation_effect=FrozenMap({}),
            )

        if do_scry_draw and player_has_library_cards(host_or_query, controller):
            continuation = dict(effect)
            continuation["controller"] = controller
            continuation["source_ref"] = source_ref
            continuation["x_value"] = x_value
            request = SemanticChoiceRequest(
                prompt=f"{MULTIPLE_CHOICE_NAME}: Scry 1 — put the top card of your library on the top or bottom.",
                choice=ScalarChoice(
                    field_name="scry_position",
                    legal_values=LEGAL_LIBRARY_POSITIONS,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": MULTIPLE_CHOICE_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_value,
                        "step": "scry_1",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        if do_bounce:
            return _bounce_player_preparation(
                host_or_query,
                controller,
                source_ref,
                effect,
                also_create_token=do_token,
            )

        if do_token:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="multiple_choice_create_token"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MultipleChoiceTokenIntent(
                        controller=controller,
                        source_ref=source_ref,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="multiple_choice_empty_library"),
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        step = str(request.public_context.get("step") or "")

        if step == "scry_1":
            scry_position = _extract_single_value(response, "scry_position")
            if scry_position not in LEGAL_LIBRARY_POSITIONS:
                raise SemanticChoiceError(
                    f"Illegal scry position for {MULTIPLE_CHOICE_NAME}: {scry_position!r}"
                )
            x_value = _coerce_x_value(item, effect)
            _, do_bounce, do_token = multiple_choice_modes(x_value)
            prepend: list[FrozenMap] = []
            if do_bounce:
                prepend.append(
                    FrozenMap(
                        {
                            "op": MULTIPLE_CHOICE_BOUNCE_PLAYER_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "also_create_token": bool(do_token),
                        }
                    )
                )
            elif do_token:
                prepend.append(
                    FrozenMap(
                        {
                            "op": MULTIPLE_CHOICE_TOKEN_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    )
                )
            return SemanticChoiceCompletion(
                intents=(
                    MultipleChoiceScryDrawIntent(
                        controller=controller,
                        source_ref=source_ref,
                        scry_position=scry_position,
                    ),
                ),
                prepend_effects=tuple(prepend),
            )

        also_create_token = bool(effect.get("also_create_token"))
        return _bounce_player_completion(
            host_or_query,
            controller,
            source_ref,
            request,
            response,
            also_create_token=also_create_token,
        )


@dataclass(frozen=True)
class MultipleChoiceBouncePlayerChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_BOUNCE_PLAYER_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_BOUNCE_PLAYER_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        also_create_token = bool(effect.get("also_create_token"))
        return _bounce_player_preparation(
            host_or_query,
            controller,
            source_ref,
            effect,
            also_create_token=also_create_token,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        also_create_token = bool(effect.get("also_create_token"))
        return _bounce_player_completion(
            host_or_query,
            controller,
            source_ref,
            request,
            response,
            also_create_token=also_create_token,
        )


@dataclass(frozen=True)
class MultipleChoiceBounceCreatureChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_BOUNCE_CREATURE_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_BOUNCE_CREATURE_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_player = str(effect.get("chosen_player") or controller)
        also_create_token = bool(effect.get("also_create_token"))
        legal_refs = legal_controlled_battlefield_creatures(host_or_query, chosen_player)
        if not legal_refs:
            prep_intents: list[Any] = [
                MultipleChoiceBounceIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_player=chosen_player,
                    target_ref=None,
                    declined=False,
                )
            ]
            if also_create_token:
                prep_intents.append(
                    MultipleChoiceTokenIntent(
                        controller=controller,
                        source_ref=source_ref,
                    )
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures_to_bounce"),
                continuation_effect=FrozenMap({}),
                preparation_intents=tuple(prep_intents),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MULTIPLE_CHOICE_NAME}: {chosen_player} chooses a creature they control to return to its owner's hand.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MULTIPLE_CHOICE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "chosen_player": chosen_player,
                    "also_create_token": also_create_token,
                    "step": "choose_creature_to_bounce",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_player = str(effect.get("chosen_player") or controller)
        also_create_token = bool(effect.get("also_create_token"))
        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature choice for {MULTIPLE_CHOICE_NAME}: {target_ref!r}"
            )
        intents: list[Any] = [
            MultipleChoiceBounceIntent(
                controller=controller,
                source_ref=source_ref,
                chosen_player=chosen_player,
                target_ref=target_ref,
                declined=False,
            )
        ]
        if also_create_token:
            intents.append(
                MultipleChoiceTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                )
            )
        return SemanticChoiceCompletion(intents=tuple(intents))


@dataclass(frozen=True)
class MultipleChoiceTokenChoiceHandler:
    handler_id: str = MULTIPLE_CHOICE_TOKEN_HANDLER_ID
    operation: str = MULTIPLE_CHOICE_TOKEN_OP
    capability: str = MULTIPLE_CHOICE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (MULTIPLE_CHOICE_CAPABILITY,)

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
            auto_continue=AutoContinue(reason="multiple_choice_create_token"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                MultipleChoiceTokenIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=())


@dataclass(frozen=True)
class NotForgottenChoiceHandler:
    handler_id: str = NOT_FORGOTTEN_HANDLER_ID
    operation: str = NOT_FORGOTTEN_OP
    capability: str = NOT_FORGOTTEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 115.1",
        "CR 401.2",
        "CR 404.1",
        "CR 608.2",
        "CR 702.9",
    )
    capability_dependencies: tuple[str, ...] = (NOT_FORGOTTEN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_graveyard_cards(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_graveyard_cards"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{NOT_FORGOTTEN_NAME}: Choose target card in a graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": NOT_FORGOTTEN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "step": "choose_target_graveyard_card",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal graveyard target for {NOT_FORGOTTEN_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": NOT_FORGOTTEN_POSITION_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class NotForgottenPositionChoiceHandler:
    handler_id: str = NOT_FORGOTTEN_POSITION_HANDLER_ID
    operation: str = NOT_FORGOTTEN_POSITION_OP
    capability: str = NOT_FORGOTTEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 401.2",
        "CR 608.2",
        "CR 702.9",
    )
    capability_dependencies: tuple[str, ...] = (NOT_FORGOTTEN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        request = SemanticChoiceRequest(
            prompt=f"{NOT_FORGOTTEN_NAME}: Put {target_ref} on the top or bottom of its owner's library?",
            choice=ScalarChoice(
                field_name="position",
                legal_values=LEGAL_LIBRARY_POSITIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NOT_FORGOTTEN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "step": "choose_library_position",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        position = _extract_single_value(response, "position")
        if position not in LEGAL_LIBRARY_POSITIONS:
            raise SemanticChoiceError(
                f"Illegal library position for {NOT_FORGOTTEN_NAME}: {position!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                NotForgottenIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    position=position,
                ),
            ),
        )


P2_B6_49_CHOICE_HANDLERS = (
    MultipleChoiceChoiceHandler(),
    MultipleChoiceBouncePlayerChoiceHandler(),
    MultipleChoiceBounceCreatureChoiceHandler(),
    MultipleChoiceTokenChoiceHandler(),
    NotForgottenChoiceHandler(),
    NotForgottenPositionChoiceHandler(),
)
