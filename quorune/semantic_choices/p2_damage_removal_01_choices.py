"""Consolidated P2 Stage B choices module: p2_damage_removal_01_choices.

Bundles: p2_b5_42_choices, p2_b7_36_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_damage_removal_08_runtime import (
    HEARTLESS_ACT_CAPABILITY,
    HEARTLESS_ACT_DESTROY_HANDLER_ID,
    HEARTLESS_ACT_DESTROY_OP,
    HEARTLESS_ACT_HANDLER_ID,
    HEARTLESS_ACT_MAX_REMOVE_COUNTERS,
    HEARTLESS_ACT_MODE_DESTROY,
    HEARTLESS_ACT_MODE_REMOVE,
    HEARTLESS_ACT_MODES,
    HEARTLESS_ACT_NAME,
    HEARTLESS_ACT_OP,
    HEARTLESS_ACT_REMOVE_HANDLER_ID,
    HEARTLESS_ACT_REMOVE_OP,
    TURTLE_TRACKS_CAPABILITY,
    TURTLE_TRACKS_HANDLER_ID,
    TURTLE_TRACKS_NAME,
    TURTLE_TRACKS_OP,
    TURTLE_TRACKS_SEARCH_HANDLER_ID,
    TURTLE_TRACKS_SEARCH_OP,
    HeartlessActDestroyIntent,
    HeartlessActModeIntent,
    HeartlessActRemoveCountersIntent,
    TurtleTracksSearchIntent,
    TurtleTracksTargetsIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_basic_lands_in_library,
    legal_creatures_any,
    legal_creatures_no_counters,
    legal_players_in_apnap_order,
    order_players_apnap,
    validate_counter_removals,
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
from ..semantic_runtime.p2_damage_removal_10_runtime import (
    BURNING_TREE_SHAMAN_CAPABILITY,
    BURNING_TREE_SHAMAN_HANDLER_ID,
    BURNING_TREE_SHAMAN_NAME,
    BURNING_TREE_SHAMAN_OP,
    JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY,
    JAGGED_POPPET_DEALT_DAMAGE_HANDLER_ID,
    JAGGED_POPPET_DEALT_DAMAGE_OP,
    JAGGED_POPPET_HELLBENT_CAPABILITY,
    JAGGED_POPPET_HELLBENT_HANDLER_ID,
    JAGGED_POPPET_HELLBENT_OP,
    JAGGED_POPPET_NAME,
    BurningTreeShamanDamageIntent,
    JaggedPoppetDealtDamageDiscardIntent,
    JaggedPoppetHellbentDiscardIntent,
    _coerce_non_negative_int,
    is_hellbent,
    is_non_mana_ability_activation,
    player_hand_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b5_42_choices ===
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
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                return str(val) if val else None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_counters_mapping(response: Any) -> dict[str, int] | None:
    raw = response.get("counters") if isinstance(response, Mapping) else None
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise SemanticChoiceError(f"Unsupported counters payload: {type(raw).__name__}")
    return {str(k): int(v) for k, v in raw.items()}


def _turtle_tracks_search_followup(
    *,
    seat: str,
    controller: str,
    source_ref: str,
) -> dict[str, Any]:
    return {
        "op": TURTLE_TRACKS_SEARCH_OP,
        "p2_b5_42_version": 1,
        "_actor": seat,
        "_controller": controller,
        "_source_ref": source_ref,
        "player": seat,
    }


def _heartless_act_followup(
    *,
    mode: str,
    actor: str,
    source_ref: str,
    target_ref: str | None = None,
    counters: dict[str, int] | None = None,
) -> dict[str, Any]:
    op = HEARTLESS_ACT_DESTROY_OP if mode == HEARTLESS_ACT_MODE_DESTROY else HEARTLESS_ACT_REMOVE_OP
    followup: dict[str, Any] = {
        "op": op,
        "p2_b5_42_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
    }
    if target_ref is not None:
        followup["target_ref"] = target_ref
    if mode == HEARTLESS_ACT_MODE_REMOVE and counters is not None:
        followup["counters"] = dict(counters)
    return followup


# ---------------------------------------------------------------------------
# 1. Turtle Tracks — choose any number of target players
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TurtleTracksChoiceHandler:
    operation: str = TURTLE_TRACKS_OP
    handler_id: str = TURTLE_TRACKS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.any_number_players_search_basic_land"
    rule_references: tuple[str, ...] = ("101.4", "115.1", "608.2", "701.19", "701.20")
    capability_dependencies: tuple[str, ...] = (TURTLE_TRACKS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_42_version",
        "_actor",
        "_source_ref",
        "target_players",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = ("state.events",)
    replay_fixture: str = "turtle_tracks_choose_target_players"

    def _validate_players(self, seats: tuple[str, ...], legal: tuple[str, ...]) -> None:
        if len(set(seats)) != len(seats):
            raise SemanticChoiceError(f"Target players must be distinct for {TURTLE_TRACKS_NAME}")
        legal_set = set(legal)
        for seat in seats:
            if seat not in legal_set:
                raise SemanticChoiceError(
                    f"Illegal target player for {TURTLE_TRACKS_NAME}: {seat}"
                )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_42_version for {TURTLE_TRACKS_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_players_in_apnap_order(context)

        if "target_players" in effect or "player_seats" in effect:
            raw_key = "target_players" if "target_players" in effect else "player_seats"
            seats = _extract_str_tuple(effect.get(raw_key), "target_players", "player_seats")
            self._validate_players(seats, legal)
            ordered = order_players_apnap(context, seats)
            prepend = tuple(
                _turtle_tracks_search_followup(
                    seat=seat,
                    controller=actor,
                    source_ref=source_ref,
                )
                for seat in ordered
            )
            intent = TurtleTracksTargetsIntent(
                actor=actor,
                source_ref=source_ref,
                target_players=ordered,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TURTLE_TRACKS_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_players": ordered,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_players",
                    prepend_effects=prepend,
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose any number of target players for {TURTLE_TRACKS_NAME}: "
                f"{', '.join(legal)}."
            ),
            choice=ScalarChoice(
                field_name="target_players",
                legal_values=legal,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TURTLE_TRACKS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": TURTLE_TRACKS_OP,
                    "p2_b5_42_version": 1,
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
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_42_version for {TURTLE_TRACKS_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_players_in_apnap_order(context)
        seats = _extract_str_tuple(response, "target_players", "player_seats", "players")
        self._validate_players(seats, legal)
        ordered = order_players_apnap(context, seats)
        prepend = tuple(
            _turtle_tracks_search_followup(
                seat=seat,
                controller=actor,
                source_ref=source_ref,
            )
            for seat in ordered
        )
        intent = TurtleTracksTargetsIntent(
            actor=actor,
            source_ref=source_ref,
            target_players=ordered,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


# ---------------------------------------------------------------------------
# 2. Turtle Tracks — each targeted player may search for a basic land
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TurtleTracksSearchChoiceHandler:
    operation: str = TURTLE_TRACKS_SEARCH_OP
    handler_id: str = TURTLE_TRACKS_SEARCH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_basic_land_to_battlefield"
    rule_references: tuple[str, ...] = ("608.2", "701.19", "701.20")
    capability_dependencies: tuple[str, ...] = (TURTLE_TRACKS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_42_version",
        "_actor",
        "_controller",
        "_source_ref",
        "player",
        "card_ref",
        "decline",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "player",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
    )
    replay_fixture: str = "turtle_tracks_search_basic_land"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_42_version for {TURTLE_TRACKS_NAME} (search)"
            )
        actor = str(effect.get("player") or effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_basic_lands_in_library(context, actor)

        if effect.get("decline") is True:
            intent = TurtleTracksSearchIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=None,
                decline=True,
                shuffle=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TURTLE_TRACKS_SEARCH_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "player": actor,
                        "decline": True,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="declined_search", prepend_effects=()),
            )

        if "card_ref" in effect:
            card_ref = _extract_optional_str(effect.get("card_ref"), "card_ref")
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal basic land choice for {TURTLE_TRACKS_NAME}: {card_ref}"
                )
            intent = TurtleTracksSearchIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=card_ref,
                decline=False,
                shuffle=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TURTLE_TRACKS_SEARCH_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "player": actor,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="presupplied_card", prepend_effects=()),
            )

        if not legal:
            intent = TurtleTracksSearchIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=None,
                decline=False,
                shuffle=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TURTLE_TRACKS_SEARCH_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "player": actor,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="no_basic_lands", prepend_effects=()),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{actor} may search their library for a basic land card to put onto "
                f"the battlefield ({TURTLE_TRACKS_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("library",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TURTLE_TRACKS_NAME,
                    "source_ref": source_ref,
                    "player": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": TURTLE_TRACKS_SEARCH_OP,
                    "p2_b5_42_version": 1,
                    "_actor": actor,
                    "_controller": controller,
                    "_source_ref": source_ref,
                    "player": actor,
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
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_42_version for {TURTLE_TRACKS_NAME} (search)"
            )
        actor = str(effect.get("player") or effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_basic_lands_in_library(context, actor)

        decline = isinstance(response, Mapping) and response.get("decline") is True
        if decline:
            intent = TurtleTracksSearchIntent(
                actor=actor,
                controller=controller,
                source_ref=source_ref,
                card_ref=None,
                decline=True,
                shuffle=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        card_ref = _extract_optional_str(response, "card_ref", "selected_ref", "ref")
        if card_ref is not None and card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal basic land choice for {TURTLE_TRACKS_NAME}: {card_ref}"
            )
        intent = TurtleTracksSearchIntent(
            actor=actor,
            controller=controller,
            source_ref=source_ref,
            card_ref=card_ref,
            decline=False,
            shuffle=True,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Heartless Act — modal choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HeartlessActChoiceHandler:
    operation: str = HEARTLESS_ACT_OP
    handler_id: str = HEARTLESS_ACT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_destroy_or_remove_counters"
    rule_references: tuple[str, ...] = ("115.1", "608.2b", "700.2", "701.7")
    capability_dependencies: tuple[str, ...] = (HEARTLESS_ACT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_42_version",
        "_actor",
        "_source_ref",
        "mode",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
    )
    mutation_path: tuple[str, ...] = ("state.events",)
    replay_fixture: str = "heartless_act_modal_choice"

    def _validate_mode(self, mode: str) -> None:
        if mode not in HEARTLESS_ACT_MODES:
            raise SemanticChoiceError(f"Illegal mode for {HEARTLESS_ACT_NAME}: {mode}")

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_42_version for {HEARTLESS_ACT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "mode" in effect:
            mode = _extract_optional_str(effect.get("mode"), "mode") or ""
            self._validate_mode(mode)
            target_ref = _extract_optional_str(effect.get("target_ref"), "target_ref") if "target_ref" in effect else None
            counters = _extract_counters_mapping(effect) if "counters" in effect else None
            followup = _heartless_act_followup(
                mode=mode,
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                counters=counters,
            )
            intent = HeartlessActModeIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": HEARTLESS_ACT_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mode",
                    prepend_effects=(followup,),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose one mode for {HEARTLESS_ACT_NAME}: "
                f"{', '.join(HEARTLESS_ACT_MODES)}."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=HEARTLESS_ACT_MODES,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": HEARTLESS_ACT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": HEARTLESS_ACT_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": HEARTLESS_ACT_OP,
                    "p2_b5_42_version": 1,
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
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_42_version for {HEARTLESS_ACT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        mode = _extract_optional_str(response, "mode") or ""
        self._validate_mode(mode)
        target_ref = (
            _extract_optional_str(response, "target_ref")
            if isinstance(response, Mapping) and "target_ref" in response
            else None
        )
        counters = _extract_counters_mapping(response) if isinstance(response, Mapping) and "counters" in response else None
        followup = _heartless_act_followup(
            mode=mode,
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            counters=counters,
        )
        intent = HeartlessActModeIntent(
            actor=actor,
            source_ref=source_ref,
            mode=mode,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 4. Heartless Act — destroy target creature with no counters on it
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HeartlessActDestroyChoiceHandler:
    operation: str = HEARTLESS_ACT_DESTROY_OP
    handler_id: str = HEARTLESS_ACT_DESTROY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.destroy_creature_no_counters"
    rule_references: tuple[str, ...] = ("115.1", "608.2b", "701.7")
    capability_dependencies: tuple[str, ...] = (HEARTLESS_ACT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_42_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
    )
    replay_fixture: str = "heartless_act_destroy_no_counters"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_42_version for {HEARTLESS_ACT_NAME} (destroy)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_no_counters(context)

        if "target_ref" in effect:
            target_ref = _extract_optional_str(effect.get("target_ref"), "target_ref")
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {HEARTLESS_ACT_NAME} (destroy): {target_ref}"
                )
            intent = HeartlessActDestroyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": HEARTLESS_ACT_DESTROY_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="presupplied_target", prepend_effects=()),
            )

        if not legal:
            intent = HeartlessActDestroyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": HEARTLESS_ACT_DESTROY_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="no_legal_targets", prepend_effects=()),
            )

        request = SemanticChoiceRequest(
            prompt=f"Destroy target creature with no counters on it ({HEARTLESS_ACT_NAME}).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": HEARTLESS_ACT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": HEARTLESS_ACT_DESTROY_OP,
                    "p2_b5_42_version": 1,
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
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_42_version for {HEARTLESS_ACT_NAME} (destroy)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_no_counters(context)

        target_ref = _extract_optional_str(response, "target_ref", "selected_ref", "ref")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {HEARTLESS_ACT_NAME} (destroy): {target_ref}"
            )
        intent = HeartlessActDestroyIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Heartless Act — remove up to three counters from target creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HeartlessActRemoveCountersChoiceHandler:
    operation: str = HEARTLESS_ACT_REMOVE_OP
    handler_id: str = HEARTLESS_ACT_REMOVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.remove_counters_from_creature"
    rule_references: tuple[str, ...] = ("115.1", "122.1", "608.2b")
    capability_dependencies: tuple[str, ...] = (HEARTLESS_ACT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_42_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "max_remove",
    )
    mutation_path: tuple[str, ...] = ("state.cards.counters",)
    replay_fixture: str = "heartless_act_remove_counters"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_42_version for {HEARTLESS_ACT_NAME} (remove)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_any(context)

        if "target_ref" in effect:
            target_ref = _extract_optional_str(effect.get("target_ref"), "target_ref")
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {HEARTLESS_ACT_NAME} (remove): {target_ref}"
                )
            counters_tuple: tuple[tuple[str, int], ...] | None = None
            counters_payload = None
            if "counters" in effect:
                counters_map = _extract_counters_mapping(effect)
                if target_ref is not None and counters_map is not None:
                    card = _card_by_object_id_or_ref(context, target_ref)
                    ok, reason, cleaned = validate_counter_removals(card, counters_map)
                    if not ok:
                        raise SemanticChoiceError(reason)
                    counters_tuple = tuple(sorted(cleaned.items()))
                    counters_payload = dict(cleaned)
            intent = HeartlessActRemoveCountersIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                counters=counters_tuple,
                turn_sequence=turn_seq,
            )
            cont: dict[str, Any] = {
                "op": HEARTLESS_ACT_REMOVE_OP,
                "p2_b5_42_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "target_ref": target_ref,
            }
            if counters_payload is not None:
                cont["counters"] = counters_payload
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="presupplied_target", prepend_effects=()),
            )

        if not legal:
            intent = HeartlessActRemoveCountersIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                counters=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": HEARTLESS_ACT_REMOVE_OP,
                        "p2_b5_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="no_legal_targets", prepend_effects=()),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Remove up to {HEARTLESS_ACT_MAX_REMOVE_COUNTERS} counters from "
                f"target creature ({HEARTLESS_ACT_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": HEARTLESS_ACT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "max_remove": HEARTLESS_ACT_MAX_REMOVE_COUNTERS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": HEARTLESS_ACT_REMOVE_OP,
                    "p2_b5_42_version": 1,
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
        if effect.get("p2_b5_42_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_42_version for {HEARTLESS_ACT_NAME} (remove)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_any(context)

        target_ref = _extract_optional_str(response, "target_ref", "selected_ref", "ref")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {HEARTLESS_ACT_NAME} (remove): {target_ref}"
            )
        counters_tuple: tuple[tuple[str, int], ...] | None = None
        if isinstance(response, Mapping) and "counters" in response:
            counters_map = _extract_counters_mapping(response)
            card = _card_by_object_id_or_ref(context, target_ref)
            ok, reason, cleaned = validate_counter_removals(card, counters_map)
            if not ok:
                raise SemanticChoiceError(reason)
            counters_tuple = tuple(sorted(cleaned.items()))

        intent = HeartlessActRemoveCountersIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            counters=counters_tuple,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_42_CHOICE_HANDLERS = (
    TurtleTracksChoiceHandler(),
    TurtleTracksSearchChoiceHandler(),
    HeartlessActChoiceHandler(),
    HeartlessActDestroyChoiceHandler(),
    HeartlessActRemoveCountersChoiceHandler(),
)


# === p2_b7_36_choices ===
def _extract_discard_refs(response: Any) -> tuple[str, ...]:
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for entry in response:
            if not isinstance(entry, str) or not entry:
                raise SemanticChoiceError(
                    f"Expected card ref string in discard selection for '{JAGGED_POPPET_NAME}', got {entry!r}"
                )
            out.append(entry)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in ("discard_refs", "refs", "selected_refs", "value", "choice"):
            if key in response:
                return _extract_discard_refs(response[key])
    raise SemanticChoiceError(
        f"Expected discard refs for '{JAGGED_POPPET_NAME}', got {response!r}"
    )


def _validate_discard_selection(
    selected: tuple[str, ...],
    legal_refs: tuple[str, ...],
    required_count: int,
    label: str,
) -> tuple[str, ...]:
    if len(selected) != required_count:
        raise SemanticChoiceError(
            f"{label}: expected exactly {required_count} card(s) to discard, got {len(selected)}"
        )
    if len(set(selected)) != len(selected):
        raise SemanticChoiceError(
            f"{label}: duplicate card refs in discard selection {selected!r}"
        )
    legal_set = set(legal_refs)
    illegal = [ref for ref in selected if ref not in legal_set]
    if illegal:
        raise SemanticChoiceError(
            f"{label}: illegal card ref(s) in discard selection: {illegal!r}"
        )
    return selected


@dataclass(frozen=True)
class BurningTreeShamanChoiceHandler:
    handler_id: str = BURNING_TREE_SHAMAN_HANDLER_ID
    operation: str = BURNING_TREE_SHAMAN_OP
    capability: str = BURNING_TREE_SHAMAN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3a",
        "CR 602.1",
        "CR 603.2",
        "CR 605.1a",
    )
    capability_dependencies: tuple[str, ...] = (BURNING_TREE_SHAMAN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        activating_player = str(effect.get("activating_player") or "")
        non_mana = is_non_mana_ability_activation(effect)
        if not non_mana:
            reason = "burning_tree_shaman_mana_ability_ignored"
        elif not activating_player:
            reason = "burning_tree_shaman_missing_activating_player"
        else:
            reason = "burning_tree_shaman_deal_1_damage"
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason=reason),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                BurningTreeShamanDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    activating_player=activating_player,
                    is_mana_ability=not non_mana,
                    damage_amount=1,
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
        raise SemanticChoiceError(
            f"{BURNING_TREE_SHAMAN_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class JaggedPoppetDealtDamageChoiceHandler:
    handler_id: str = JAGGED_POPPET_DEALT_DAMAGE_HANDLER_ID
    operation: str = JAGGED_POPPET_DEALT_DAMAGE_OP
    capability: str = JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 609.3",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        hand_refs = player_hand_refs(host_or_query, controller)

        if damage_amount <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_no_damage"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetDealtDamageDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damage_amount=damage_amount,
                        discard_refs=(),
                    ),
                ),
            )

        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hand_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetDealtDamageDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damage_amount=damage_amount,
                        discard_refs=(),
                    ),
                ),
            )

        if len(hand_refs) <= damage_amount:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_discard_entire_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetDealtDamageDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damage_amount=damage_amount,
                        discard_refs=hand_refs,
                    ),
                ),
            )

        required = min(damage_amount, len(hand_refs))
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["damage_amount"] = damage_amount
        continuation["legal_refs"] = hand_refs
        continuation["required_count"] = required

        request = SemanticChoiceRequest(
            prompt=(
                f"{JAGGED_POPPET_NAME}: Choose {required} card(s) from your hand to discard."
            ),
            choice=ObjectChoice(
                field_name="discard_refs",
                legal_refs=hand_refs,
                zones=("hand",),
                minimum=required,
                maximum=min(required, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": JAGGED_POPPET_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage_amount": damage_amount,
                    "required_count": required,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        legal_refs = tuple(effect.get("legal_refs") or player_hand_refs(host_or_query, controller))
        required = min(damage_amount, len(legal_refs))
        selected = _validate_discard_selection(
            _extract_discard_refs(response),
            legal_refs,
            required,
            JAGGED_POPPET_NAME,
        )
        return SemanticChoiceCompletion(
            intents=(
                JaggedPoppetDealtDamageDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    damage_amount=damage_amount,
                    discard_refs=selected,
                ),
            ),
        )


@dataclass(frozen=True)
class JaggedPoppetHellbentChoiceHandler:
    handler_id: str = JAGGED_POPPET_HELLBENT_HANDLER_ID
    operation: str = JAGGED_POPPET_HELLBENT_OP
    capability: str = JAGGED_POPPET_HELLBENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 603.4",
        "CR 609.3",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (JAGGED_POPPET_HELLBENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        damaged_player = str(effect.get("damaged_player") or "")
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        is_combat_damage = bool(effect.get("is_combat_damage", True))

        if not is_combat_damage:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hellbent_not_combat_damage"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=(),
                        is_combat_damage=False,
                    ),
                ),
            )

        if not damaged_player or damage_amount <= 0 or not is_hellbent(host_or_query, controller):
            if not damaged_player:
                reason = "jagged_poppet_hellbent_missing_damaged_player"
            elif damage_amount <= 0:
                reason = "jagged_poppet_hellbent_no_damage"
            else:
                reason = "jagged_poppet_hellbent_not_met"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=reason),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=(),
                        is_combat_damage=is_combat_damage,
                    ),
                ),
            )

        target_hand_refs = player_hand_refs(host_or_query, damaged_player)
        if not target_hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hellbent_target_hand_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=(),
                        is_combat_damage=is_combat_damage,
                    ),
                ),
            )

        if len(target_hand_refs) <= damage_amount:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hellbent_discard_entire_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=target_hand_refs,
                        is_combat_damage=is_combat_damage,
                    ),
                ),
            )

        required = min(damage_amount, len(target_hand_refs))
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["damaged_player"] = damaged_player
        continuation["damage_amount"] = damage_amount
        continuation["is_combat_damage"] = is_combat_damage
        continuation["legal_refs"] = target_hand_refs
        continuation["required_count"] = required

        request = SemanticChoiceRequest(
            prompt=(
                f"{JAGGED_POPPET_NAME} (Hellbent): {damaged_player} must choose "
                f"{required} card(s) from hand to discard."
            ),
            choice=ObjectChoice(
                field_name="discard_refs",
                legal_refs=target_hand_refs,
                zones=("hand",),
                minimum=required,
                maximum=min(required, len(target_hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": JAGGED_POPPET_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "damaged_player": damaged_player,
                    "source_ref": source_ref,
                    "damage_amount": damage_amount,
                    "required_count": required,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        damaged_player = str(effect.get("damaged_player") or "")
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        is_combat_damage = bool(effect.get("is_combat_damage", True))
        legal_refs = tuple(
            effect.get("legal_refs") or player_hand_refs(host_or_query, damaged_player)
        )
        required = min(damage_amount, len(legal_refs))
        selected = _validate_discard_selection(
            _extract_discard_refs(response),
            legal_refs,
            required,
            f"{JAGGED_POPPET_NAME} (Hellbent)",
        )
        return SemanticChoiceCompletion(
            intents=(
                JaggedPoppetHellbentDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    damaged_player=damaged_player,
                    damage_amount=damage_amount,
                    discard_refs=selected,
                    is_combat_damage=is_combat_damage,
                ),
            ),
        )


P2_B7_36_CHOICE_HANDLERS = (
    BurningTreeShamanChoiceHandler(),
    JaggedPoppetDealtDamageChoiceHandler(),
    JaggedPoppetHellbentChoiceHandler(),
)
