"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-163``
(``p2-b4-43``).

1. ``ReverseTheSandsChoiceHandler`` — Lets the controller choose any number of
   players currently in the game and assign each a permutation of their current
   life totals (non-targeting, CR 119.5/119.7), or auto-continues when
   pre-supplied / fewer than two players are in the game.
2. ``WhimsOfTheFatesChoiceHandler`` — In APNAP order starting with the
   controller, has each player separate all permanents they control into three
   piles (empty piles allowed), then deterministically selects one pile at
   random per player and sacrifices those permanents simultaneously via
   ``ZoneTransitionOwner.move_cards_simultaneously``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.context import SemanticNodeError
from ..semantic_runtime.p2_b4_43_runtime import (
    REVERSE_THE_SANDS_CAPABILITY,
    REVERSE_THE_SANDS_HANDLER_ID,
    REVERSE_THE_SANDS_NAME,
    REVERSE_THE_SANDS_OP,
    WHIMS_OF_THE_FATES_CAPABILITY,
    WHIMS_OF_THE_FATES_HANDLER_ID,
    WHIMS_OF_THE_FATES_NAME,
    WHIMS_OF_THE_FATES_OP,
    ReverseTheSandsIntent,
    WhimsOfTheFatesIntent,
    _current_turn_sequence,
    _in_game_seats,
    battlefield_permanents_controlled_by,
    normalize_life_redistribution,
    normalize_three_piles,
    resolve_whims_player_order,
)
from .model import (
    AutoContinue,
    DecisionMapChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_assignments_map(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        if "assignments" in raw and isinstance(raw["assignments"], Mapping):
            return dict(raw["assignments"])
        if "redistribution" in raw and isinstance(raw["redistribution"], Mapping):
            return dict(raw["redistribution"])
        if "life_distribution" in raw and isinstance(raw["life_distribution"], Mapping):
            return dict(raw["life_distribution"])
        return dict(raw)
    raise SemanticChoiceError(
        f"Unsupported Reverse the Sands response: {type(raw).__name__}"
    )


def _pile_map_to_three_piles(
    pile_map: Mapping[str, Any],
    seat: str,
) -> tuple[list[str], list[str], list[str]]:
    buckets: list[list[str]] = [[], [], []]
    label_to_idx = {
        "pile_0": 0,
        "pile_1": 1,
        "pile_2": 2,
        "0": 0,
        "1": 1,
        "2": 2,
    }
    for oid, label in pile_map.items():
        if isinstance(label, int) and not isinstance(label, bool) and label in (0, 1, 2):
            idx = label
        else:
            key = str(label)
            if key not in label_to_idx:
                raise SemanticChoiceError(
                    f"Invalid pile label {label!r} for permanent {oid!r} (player {seat!r})"
                )
            idx = label_to_idx[key]
        buckets[idx].append(str(oid))
    return (buckets[0], buckets[1], buckets[2])


def _normalize_chosen_indices(raw: Any) -> tuple[tuple[str, int], ...]:
    if not raw:
        return ()
    if not isinstance(raw, Mapping):
        raise SemanticChoiceError(
            "chosen_pile_indices must be a mapping from seat to 0, 1, or 2"
        )
    result: list[tuple[str, int]] = []
    for seat, value in raw.items():
        if not isinstance(value, int) or isinstance(value, bool) or value not in (0, 1, 2):
            raise SemanticChoiceError(
                f"Invalid chosen pile index {value!r} for player {seat!r}"
            )
        result.append((str(seat), int(value)))
    return tuple(result)


def _build_whims_intent(
    context: Any,
    actor: str,
    source_ref: str,
    seed_hint: str,
    turn_seq: int,
    raw_piles_by_player: Mapping[str, Any],
    raw_chosen_indices: Mapping[str, Any] | None,
) -> WhimsOfTheFatesIntent:
    ordered_seats = resolve_whims_player_order(context, actor)
    normalized_entries: list[
        tuple[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]]
    ] = []
    for seat in ordered_seats:
        raw_entry = raw_piles_by_player.get(seat)
        if raw_entry is None:
            controlled = battlefield_permanents_controlled_by(context, seat)
            if controlled:
                raise SemanticChoiceError(
                    f"{WHIMS_OF_THE_FATES_NAME}: missing pile separation for player {seat!r}"
                )
            three_piles: tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]] = (
                (),
                (),
                (),
            )
        elif isinstance(raw_entry, Mapping):
            three_piles = normalize_three_piles(
                context, seat, _pile_map_to_three_piles(raw_entry, seat)
            )
        else:
            three_piles = normalize_three_piles(context, seat, raw_entry)
        normalized_entries.append((seat, three_piles))

    chosen_tuple = _normalize_chosen_indices(raw_chosen_indices)
    return WhimsOfTheFatesIntent(
        actor=actor,
        piles_by_player=tuple(normalized_entries),
        chosen_pile_indices=chosen_tuple,
        source_ref=source_ref,
        seed_hint=seed_hint,
        turn_sequence=turn_seq,
    )


# ---------------------------------------------------------------------------
# 1. Reverse the Sands — redistribute any number of players' life totals
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReverseTheSandsChoiceHandler:
    operation: str = REVERSE_THE_SANDS_OP
    handler_id: str = REVERSE_THE_SANDS_HANDLER_ID
    schema_version: int = 1
    family: str = "effect.redistribute_life_totals"
    rule_references: tuple[str, ...] = ("104.3", "119.5", "119.7", "701.16")
    capability_dependencies: tuple[str, ...] = (REVERSE_THE_SANDS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_43_version",
        "_actor",
        "_source_ref",
        "assignments",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "in_game_seats",
        "current_lives",
    )
    mutation_path: tuple[str, ...] = ("players.life", "players.stats")
    replay_fixture: str = "reverse_the_sands_redistribute"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_163",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Reverse the Sands"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        for key in ("assignments", "redistribution", "life_distribution"):
            if key in effect:
                raw_map = _extract_assignments_map(effect.get(key))
                try:
                    normalized = normalize_life_redistribution(context, raw_map)
                except SemanticNodeError as exc:
                    raise SemanticChoiceError(str(exc)) from exc
                intent = ReverseTheSandsIntent(
                    actor=actor,
                    assignments=normalized,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": REVERSE_THE_SANDS_OP,
                            "p2_b4_43_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "assignments": {seat: life for seat, life in normalized},
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="presupplied_redistribution",
                        prepend_effects=(),
                    ),
                )

        seats = _in_game_seats(context)
        if len(seats) < 2:
            intent = ReverseTheSandsIntent(
                actor=actor,
                assignments=(),
                source_ref=source_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REVERSE_THE_SANDS_OP,
                        "p2_b4_43_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "assignments": {},
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="fewer_than_two_players_in_game",
                    prepend_effects=(),
                ),
            )

        state = getattr(context, "state", context)
        players = getattr(state, "players", None) or {}
        current_lives = {seat: int(getattr(players[seat], "life", 0)) for seat in seats}

        choice = DecisionMapChoice(
            field_name="assignments",
            legal_refs=seats,
            required=0,
            legal_values=seats,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{REVERSE_THE_SANDS_NAME}: redistribute any number of "
                "players' life totals."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": REVERSE_THE_SANDS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "in_game_seats": list(seats),
                    "current_lives": current_lives,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": REVERSE_THE_SANDS_OP,
                    "p2_b4_43_version": 1,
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
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Reverse the Sands"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        raw_map = _extract_assignments_map(response)
        try:
            normalized = normalize_life_redistribution(context, raw_map)
        except SemanticNodeError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        intent = ReverseTheSandsIntent(
            actor=actor,
            assignments=normalized,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Whims of the Fates — three piles per player, random sacrifice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WhimsOfTheFatesChoiceHandler:
    operation: str = WHIMS_OF_THE_FATES_OP
    handler_id: str = WHIMS_OF_THE_FATES_HANDLER_ID
    schema_version: int = 1
    family: str = "effect.three_piles_random_sacrifice"
    rule_references: tuple[str, ...] = ("101.4", "701.17", "701.18")
    capability_dependencies: tuple[str, ...] = (WHIMS_OF_THE_FATES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_43_version",
        "_actor",
        "_source_ref",
        "piles_by_player",
        "chosen_pile_indices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "player_order",
        "active_seat",
        "controlled_object_ids",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "whims_of_the_fates_piles"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_163",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Whims of the Fates"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        seed_hint = str(effect.get("_stack_id") or source_ref)
        turn_seq = _current_turn_sequence(context)

        raw_piles = effect.get("piles_by_player")
        if raw_piles is None:
            raw_piles = effect.get("player_piles")
        raw_chosen = effect.get("chosen_pile_indices")
        if raw_chosen is None:
            raw_chosen = effect.get("random_pile_by_player")

        if isinstance(raw_piles, Mapping):
            try:
                intent = _build_whims_intent(
                    context, actor, source_ref, seed_hint, turn_seq, raw_piles, raw_chosen
                )
            except SemanticNodeError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIMS_OF_THE_FATES_OP,
                        "p2_b4_43_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_piles",
                    prepend_effects=(),
                ),
            )

        ordered_seats = resolve_whims_player_order(context, actor)
        seats_with_permanents = [
            (seat, battlefield_permanents_controlled_by(context, seat))
            for seat in ordered_seats
        ]
        non_empty = [(seat, perms) for seat, perms in seats_with_permanents if perms]
        if not non_empty:
            intent = WhimsOfTheFatesIntent(
                actor=actor,
                piles_by_player=tuple((seat, ((), (), ())) for seat in ordered_seats),
                chosen_pile_indices=_normalize_chosen_indices(raw_chosen),
                source_ref=source_ref,
                seed_hint=seed_hint,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIMS_OF_THE_FATES_OP,
                        "p2_b4_43_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_permanents_on_battlefield",
                    prepend_effects=(),
                ),
            )

        active_seat, active_perms = non_empty[0]
        legal_oids = tuple(str(c.object_id) for c in active_perms)
        choice = DecisionMapChoice(
            field_name="piles",
            legal_refs=legal_oids,
            required=len(legal_oids),
            legal_values=("pile_0", "pile_1", "pile_2"),
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{WHIMS_OF_THE_FATES_NAME}: separate all permanents you "
                "control into three piles (pile_0, pile_1, pile_2)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": WHIMS_OF_THE_FATES_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "player_order": list(ordered_seats),
                    "active_seat": active_seat,
                    "controlled_object_ids": list(legal_oids),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WHIMS_OF_THE_FATES_OP,
                    "p2_b4_43_version": 1,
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
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Whims of the Fates"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        seed_hint = str(effect.get("_stack_id") or source_ref)
        turn_seq = _current_turn_sequence(context)

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"Unsupported Whims of the Fates response: {type(response).__name__}"
            )

        raw_piles = response.get("piles_by_player")
        if raw_piles is None:
            raw_piles = response.get("player_piles")
        raw_chosen = response.get("chosen_pile_indices")
        if raw_chosen is None:
            raw_chosen = response.get("random_pile_by_player")
        if raw_chosen is None:
            raw_chosen = effect.get("chosen_pile_indices")

        if isinstance(raw_piles, Mapping):
            try:
                intent = _build_whims_intent(
                    context, actor, source_ref, seed_hint, turn_seq, raw_piles, raw_chosen
                )
            except SemanticNodeError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        # Single-seat DecisionMapChoice fallback (maps oid -> pile_0/1/2)
        pile_map = response.get("piles") if isinstance(response.get("piles"), Mapping) else response
        ordered_seats = resolve_whims_player_order(context, actor)
        non_empty = [
            seat
            for seat in ordered_seats
            if battlefield_permanents_controlled_by(context, seat)
        ]
        if len(non_empty) > 1:
            raise SemanticChoiceError(
                f"{WHIMS_OF_THE_FATES_NAME}: multiple players control permanents; provide piles_by_player"
            )
        if not non_empty:
            intent = WhimsOfTheFatesIntent(
                actor=actor,
                piles_by_player=tuple((seat, ((), (), ())) for seat in ordered_seats),
                chosen_pile_indices=_normalize_chosen_indices(raw_chosen),
                source_ref=source_ref,
                seed_hint=seed_hint,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        target_seat = non_empty[0]
        raw_piles_by_player = {
            target_seat: _pile_map_to_three_piles(pile_map, target_seat)
        }
        try:
            intent = _build_whims_intent(
                context, actor, source_ref, seed_hint, turn_seq, raw_piles_by_player, raw_chosen
            )
        except SemanticNodeError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B4_43_CHOICE_HANDLERS = (
    ReverseTheSandsChoiceHandler(),
    WhimsOfTheFatesChoiceHandler(),
)
