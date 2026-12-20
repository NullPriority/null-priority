"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-218``
(``p2-b5-38``).

1. ``CaseyRaphHotheadsChoiceHandler`` — Modal ETB trigger choosing one or both
   modes (each mode must target a different player).
2. ``CaseyRaphExileTopChoiceHandler`` — Target player exiles the top card of
   their library and may play it without paying its mana cost until their next
   end step.
3. ``CaseyRaphTreasuresChoiceHandler`` — Target player creates two Treasure
   tokens.
4. ``DonatelloScienceLessonChoiceHandler`` — Tap up to two target creatures;
   up to two target players each draw a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_38_runtime import (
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
