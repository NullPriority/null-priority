from __future__ import annotations

"""Typed current- and previous-turn history ownership."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from .model import TurnHistory, TurnHistoryEvent, TurnHistoryEventKind
from .turn_history_model import LAND_PLAY_HISTORY_EVENT
from .turn_history_model import DRAWN_HAND_CARD_EVENT, EXERTED_PERMANENT_EVENT, FIRST_EQUIP_ACTIVATION


def reset_turn_history(history: TurnHistory, turn_sequence: int) -> TurnHistory:
    """Start an empty current-turn journal without changing its event mode."""
    return TurnHistory(
        turn_sequence=turn_sequence,
        departure_history_version=history.departure_history_version,
        arrival_history_version=history.arrival_history_version,
        mill_history_version=history.mill_history_version,
        spell_origin_history_version=history.spell_origin_history_version,
        spell_color_history_version=history.spell_color_history_version,
        spell_cast_value_history_version=history.spell_cast_value_history_version,
        treasure_cast_history_version=history.treasure_cast_history_version,
        plus_one_counter_placement_history_version=history.plus_one_counter_placement_history_version,
        controlled_creature_counter_history_version=history.controlled_creature_counter_history_version,
        creature_counter_placement_history_version=history.creature_counter_placement_history_version,
        permanent_counter_receipt_history_version=history.permanent_counter_receipt_history_version,
        permanent_entry_token_history_version=history.permanent_entry_token_history_version,
        entry_creature_subtype_history_version=history.entry_creature_subtype_history_version,
        combat_phase_history_version=history.combat_phase_history_version,
        first_combat_progress="pending" if history.first_combat_progress is not None else None,
        combat_phases_begun=0 if history.combat_phase_history_version is not None else None,
        creature_spell_counter_history_version=history.creature_spell_counter_history_version,
        graveyard_type_history_version=history.graveyard_type_history_version,
        spell_mana_history_version=history.spell_mana_history_version,
        crime_history_version=history.crime_history_version,
        committed_occurrence_history_version=history.committed_occurrence_history_version,
        damage_life_history_version=history.damage_life_history_version,
        permanent_death_history_version=history.permanent_death_history_version,
        death_name_history_version=history.death_name_history_version,
        public_movement_history_version=history.public_movement_history_version,
        first_life_gain_history_version=history.first_life_gain_history_version,
        venture_history_version=history.venture_history_version,
        land_play_history_version=history.land_play_history_version,
        draw_identity_history_version=history.draw_identity_history_version,
        exert_occurrence_history_version=history.exert_occurrence_history_version,
        equip_activation_history_version=history.equip_activation_history_version,
        crew_history_version=history.crew_history_version,
        cycling_history_version=history.cycling_history_version,
        loyalty_permission_history_version=history.loyalty_permission_history_version,
    )


def record_begun_combat_phase(state) -> None:
    history = state.turn_history
    if history is None or history.combat_phase_history_version is None:
        return
    from .native_rules import native
    native_next_combat_phase_count = native.native_next_combat_phase_count

    if history.turn_sequence != state.turn_sequence:
        raise ValueError("Combat phase history does not match the active turn")
    history.combat_phases_begun = native_next_combat_phase_count(history.combat_phase_history_version,
                                                                history.combat_phases_begun)


def roll_turn_history(
    history: TurnHistory | None,
    *,
    next_turn_sequence: int,
    previous_active_player: str | None,
) -> TurnHistory | None:
    """Retain one bounded spell-count summary and start the next journal.

    ``None`` is the historical Game Record v3 compatibility mode and stays
    disabled. A mismatched or initial journal starts clean instead of
    inventing previous-turn facts.
    """

    if history is None:
        return None
    if type(next_turn_sequence) is not int or next_turn_sequence < 1:
        raise ValueError("Next turn sequence must be a positive integer")
    if previous_active_player is not None and (
        type(previous_active_player) is not str or not previous_active_player
    ):
        raise ValueError("Previous active player must be nonempty or null")
    if (
        previous_active_player is None
        or history.turn_sequence != next_turn_sequence - 1
        or history.turn_sequence < 1
    ):
        return reset_turn_history(history, next_turn_sequence)
    counts = Counter(
        event.actor
        for event in history.events
        if event.kind == "spell_cast" and event.actor is not None
    )
    return replace(
        reset_turn_history(history, next_turn_sequence),
        previous_turn_sequence=history.turn_sequence,
        previous_active_player=previous_active_player,
        previous_spell_cast_counts=dict(sorted(counts.items())),
    )


def drawn_hand_incarnations_this_turn(history, *, turn_sequence, player):
    """Return the actor's exact draw results, or unavailable for historical state."""
    if getattr(history, "draw_identity_history_version", None) != 1:
        return None
    if history.turn_sequence != turn_sequence:
        return ()
    return tuple(event.object_incarnation for event in history.events
                 if event.kind == DRAWN_HAND_CARD_EVENT and event.actor == player)


def record_exert_occurrence(host, card, *, actor: str) -> None:
    history = getattr(host.state, "turn_history", None)
    if getattr(history, "exert_occurrence_history_version", None) == 1:
        host._record_turn_history(EXERTED_PERMANENT_EVENT, actor=actor, object_incarnation=card.logical_object_id)


def incarnation_exerted_this_turn(state, logical_object_id: str) -> bool | None:
    """Answer from committed current-turn state, with no facts invented for historical records."""
    history = getattr(state, "turn_history", None)
    if (getattr(history, "exert_occurrence_history_version", None) != 1
            or history.turn_sequence != state.turn_sequence):
        return None
    return any(event.kind == EXERTED_PERMANENT_EVENT and event.object_incarnation == logical_object_id
               for event in history.events)


def treasure_funded_casts_this_turn(state, caster: str) -> tuple[TurnHistoryEvent, ...] | None:
    """Read the caster's completed Treasure-funded spells from the current turn."""
    history = state.turn_history
    if getattr(history, "treasure_cast_history_version", None) != 1:
        return None
    return tuple(
        event for event in current_turn_history_events(history, turn_sequence=state.turn_sequence, kind="spell_cast")
        if event.actor == caster and event.treasure_mana_spent is not None
    )


def stack_departure_treasure_mana_spent(
    history: TurnHistory | None,
    origin: str | None,
    logical_object_id: str | None,
    *,
    token: bool = False,
) -> int | None:
    """Return CR 400.7d Treasure mana spent when a cast stack spell enters as a permanent."""
    if (
        getattr(history, "treasure_cast_history_version", None) != 1
        or origin != "stack"
        or token
        or type(logical_object_id) is not str
        or not logical_object_id
    ):
        return None
    matches = tuple(
        event.treasure_mana_spent
        for event in current_turn_history_events(history, turn_sequence=history.turn_sequence, kind="spell_cast")
        if event.object_incarnation == logical_object_id and event.treasure_mana_spent is not None
    )
    return matches[0] if len(matches) == 1 else None


def permanent_entry_treasure_mana_spent(state, logical_object_id: str) -> int | None:
    """Read CR 400.7d Treasure mana spent to cast the entering permanent incarnation."""
    history = getattr(state, "turn_history", None)
    if (
        getattr(history, "treasure_cast_history_version", None) != 1
        or type(logical_object_id) is not str
        or not logical_object_id
    ):
        return None
    matches = tuple(
        event.treasure_mana_spent
        for event in current_turn_history_events(history, turn_sequence=state.turn_sequence, kind="permanent_entered")
        if event.object_incarnation == logical_object_id and event.treasure_mana_spent is not None
    )
    return matches[0] if len(matches) == 1 else None


def _graveyard_departure_fact(history, card, destination: str) -> TurnHistoryEvent | None:
    if (
        getattr(history, "committed_occurrence_history_version", None) == 1
        and card.zone == "graveyard" and destination != "graveyard" and card.is_card_object
    ):
        return TurnHistoryEvent(
            "card_left_graveyard", actor=card.owner, object_incarnation=card.logical_object_id,
        )
    return None


def record_graveyard_departure(host, card, destination: str) -> None:
    event = _graveyard_departure_fact(getattr(host.state, "turn_history", None), card, destination)
    if event is not None:
        host._record_turn_history(event.kind, actor=event.actor, object_incarnation=event.object_incarnation)


def prospective_cast_history(state, source) -> TurnHistory | None:
    """Project CR 601.2a's graveyard departure before computing the cast cost."""
    history = getattr(state, "turn_history", None)
    event = _graveyard_departure_fact(history, source, "stack")
    if event is None:
        return history
    if history.turn_sequence != state.turn_sequence:
        history = reset_turn_history(history, state.turn_sequence)
    return replace(history, events=[*history.events, event])


def record_warped_spell(host, *, actor: str, object_incarnation: str) -> None:
    history = getattr(host.state, "turn_history", None)
    if getattr(history, "committed_occurrence_history_version", None) == 1:
        host._record_turn_history("spell_warped", actor=actor, object_incarnation=object_incarnation)


def committed_token_count(state, seat: str) -> int | None:
    """Read the token owner's already committed count, without inventing occurrences."""
    player = state.players.get(seat)
    if player is None:
        return None
    tracker = player.stats.get("tokens_created_by_turn", {})
    if not isinstance(tracker, Mapping):
        return None
    count = tracker.get(str(state.turn_sequence), 0)
    return count if type(count) is int and count >= 0 else None


def previous_turn_spell_cast_counts(
    history: TurnHistory | None,
    *,
    current_turn_sequence: int,
) -> dict[str, int] | None:
    """Return exact prior-turn counts, or ``None`` when unavailable."""

    if (
        history is None
        or history.schema_version != 1
        or history.turn_sequence != current_turn_sequence
        or history.previous_turn_sequence != current_turn_sequence - 1
        or history.previous_active_player is None
    ):
        return None
    return dict(history.previous_spell_cast_counts)


def current_turn_history_events(
    history: TurnHistory | None,
    *,
    turn_sequence: int,
    kind: TurnHistoryEventKind,
) -> tuple[TurnHistoryEvent, ...]:
    if (
        history is None
        or history.schema_version != 1
        or history.turn_sequence != turn_sequence
    ):
        return ()
    return tuple(event for event in history.events if event.kind == kind)


def all_event_kinds_occurred_this_turn(
    history: TurnHistory | None,
    *,
    turn_sequence: int,
    required_kinds: Iterable[TurnHistoryEventKind],
    actor: str | None = None,
) -> bool | None:
    """CR 603.1b helper: check whether all required event kinds occurred this turn.

    Returns ``None`` when the current-turn journal is absent or misaligned so
    callers never invent historical occurrences, and evaluates strictly from
    committed turn history regardless of whether any ability triggered.
    """
    required = tuple(required_kinds)
    if not required:
        raise ValueError("CR 603.1b multi-condition query requires at least one event kind")
    if (
        history is None
        or history.schema_version != 1
        or history.turn_sequence != turn_sequence
    ):
        return None
    observed = {
        event.kind
        for event in history.events
        if actor is None or event.actor == actor
    }
    return all(kind in observed for kind in required)


def land_played_this_turn(state: Any, player: str) -> bool | None:
    history = getattr(state, "turn_history", None)
    if (getattr(history, "land_play_history_version", None) != 1
            or history.turn_sequence != state.turn_sequence or history.schema_version != 1):
        return None
    return any(event.actor == player for event in current_turn_history_events(
        history, turn_sequence=state.turn_sequence, kind=LAND_PLAY_HISTORY_EVENT,
    ))


def equip_activated_this_turn(state: Any, player: str) -> bool | None:
    """Read the actor's first committed Equip activation from complete history."""
    history = getattr(state, "turn_history", None)
    if (getattr(history, "equip_activation_history_version", None) != 1
            or history.turn_sequence != state.turn_sequence or history.schema_version != 1):
        return None
    return any(event.actor == player for event in current_turn_history_events(
        history, turn_sequence=state.turn_sequence, kind=FIRST_EQUIP_ACTIVATION,
    ))


def record_first_equip_activation(host: Any, player: str, object_incarnation: str) -> None:
    if equip_activated_this_turn(host.state, player) is False:
        host._record_turn_history(FIRST_EQUIP_ACTIVATION, actor=player, object_incarnation=object_incarnation)


def record_committed_land_play(host, player: str, object_incarnation: str) -> None:
    history = getattr(host.state, "turn_history", None)
    if getattr(history, "land_play_history_version", None) == 1:
        host._record_turn_history(LAND_PLAY_HISTORY_EVENT, actor=player, object_incarnation=object_incarnation)


def ventured_this_turn(state: Any, player: str) -> bool | None:
    history = getattr(state, "turn_history", None)
    if getattr(history, "venture_history_version", None) != 1:
        return None
    return any(event.actor == player for event in current_turn_history_events(
        history, turn_sequence=state.turn_sequence, kind="first_venture",
    ))


def record_first_venture(host, player: str) -> None:
    if ventured_this_turn(host.state, player) is False:
        host._record_turn_history("first_venture", actor=player)


def record_first_life_gain(host, player: str) -> bool:
    """Claim one first occurrence after the canonical gain has committed."""
    state = getattr(host, 'state', None)
    history = getattr(state, 'turn_history', None)
    if getattr(history, 'first_life_gain_history_version', None) != 1:
        return False
    prior = current_turn_history_events(history, turn_sequence=state.turn_sequence, kind='first_life_gain')
    if any(event.target == player for event in prior):
        return False
    host._record_turn_history('first_life_gain', target=player, target_kind='player')
    return True


def record_milled_graveyard_arrivals(host, player, results) -> None:
    """Record only actual committed Mill results under the explicit new mode."""
    history = getattr(host.state,'turn_history',None)
    if history is None or getattr(history,'mill_history_version',None) != 1:
        return
    for result in results:
        card = host.state.cards.get(result.identity.object_id)
        if (result.destination != 'graveyard' or card is None or not card.is_card_object
                or card.zone != 'graveyard' or card.logical_object_id != result.destination_logical_object_id):
            continue
        host._record_turn_history('card_milled_graveyard', actor=player,
            object_incarnation=result.destination_logical_object_id)


def current_graveyard_incarnation_qualifies(history, *, turn_sequence, card, qualification) -> bool:
    """Keep word-Mill provenance distinct from generic library arrivals."""
    if qualification == 'none':
        return True
    if history is None or card.zone != 'graveyard' or not card.is_card_object:
        return False
    if qualification == 'milled_this_turn':
        if history.mill_history_version != 1:
            return False
        kind = 'card_milled_graveyard'
    elif qualification in {'library_arrival_this_turn','nonbattlefield_arrival_this_turn'}:
        if history.arrival_history_version != 1:
            return False
        kind = 'card_arrived_graveyard'
    else:
        raise ValueError('Unknown current graveyard qualification')
    return any(event.actor == card.owner and event.object_incarnation == card.logical_object_id
        and (qualification=='milled_this_turn'
             or qualification=='library_arrival_this_turn' and event.origin=='library'
             or qualification=='nonbattlefield_arrival_this_turn' and event.origin!='battlefield')
        for event in current_turn_history_events(history,turn_sequence=turn_sequence,kind=kind))


def record_food_entry_history(
    host: Any, *, controller: str, incarnation: str, types: Iterable[str], subtypes: Iterable[str],
) -> None:
    """Retain the committed effective Food fact for a registered, trusted reader."""

    history = getattr(host.state, "turn_history", None)
    if (
        getattr(history, "public_movement_history_version", None) != 1
        or "artifact" not in types or "food" not in subtypes
    ):
        return
    from .public_history_query_model import ARTIFACT_SUBTYPE_ENTRY_HISTORY_CAPABILITY
    from .turn_history_model import ARTIFACT_SUBTYPE_ENTRY_EVENT

    semantics = getattr(host, "semantics", None)
    if semantics is None or not any(
        ARTIFACT_SUBTYPE_ENTRY_HISTORY_CAPABILITY in program.capability_dependencies
        and host.semantic_program_is_current_trusted(program)
        for program in semantics.programs_for_event("creature.attacks")
    ):
        return
    if any(event.kind == ARTIFACT_SUBTYPE_ENTRY_EVENT and event.object_incarnation == incarnation
           for event in history.events):
        return
    host._record_turn_history(
        ARTIFACT_SUBTYPE_ENTRY_EVENT, actor=controller, object_incarnation=incarnation,
        target="food", target_kind="artifact_subtype",
    )


def record_creature_attack_history(
    host: Any,
    card: Any,
    target_details: Mapping[str, str],
) -> None:
    """Seal one declared attack's effective type and recipient facts."""

    effective = host._effective_card_data(card)
    types, subtypes, _supertypes = host._type_parts(
        str(effective.get("type_line") or "")
    )
    host._record_turn_history(
        "creature_attacked",
        actor=card.controller,
        object_incarnation=card.logical_object_id,
        target=target_details["target"],
        target_kind=target_details["kind"],
        types=tuple(sorted({*types, *subtypes})),
        token=bool(card.is_token) if getattr(host.state.config,'token_attack_history_version',None)==1 else None,
    )


def opponent_was_dealt_damage_this_turn(
    history: TurnHistory | None,
    *,
    turn_sequence: int,
    player: str,
    active_players: Iterable[str],
) -> bool:
    """Return the immutable CR 702.54a look-back fact for ``player``."""

    return opponent_damage_total_this_turn(
        history, turn_sequence=turn_sequence, player=player, active_players=active_players,
    ) > 0


def opponent_damage_total_this_turn(
    history: TurnHistory | None,
    *,
    turn_sequence: int,
    player: str,
    active_players: Iterable[str],
) -> int:
    """Sum actual damage to current opponents once per public damage occurrence."""

    opponents = frozenset(active_players) - {player}
    return sum(
        event.amount
        for event in current_turn_history_events(
            history,
            turn_sequence=turn_sequence,
            kind="player_damaged",
        )
        if event.target in opponents and event.amount > 0
    )


__all__ = [
    "all_event_kinds_occurred_this_turn",
    "current_turn_history_events",
    "opponent_damage_total_this_turn",
    "opponent_was_dealt_damage_this_turn",
    "previous_turn_spell_cast_counts",
    "record_creature_attack_history",
    "roll_turn_history",
    "reset_turn_history",
]


# Keep a bounded summary in checkpointed seat stats. Only public action
# kinds are counted, never hand identities or private choice payloads.
_LAST_ACTIONS = "last_active_turn_actions"
_PUBLIC_ACTIONS = ("spell_cast", "creature_attacked", LAND_PLAY_HISTORY_EVENT,
                   EXERTED_PERMANENT_EVENT, FIRST_EQUIP_ACTIVATION, "first_venture",
                   "spell_warped", "card_milled_graveyard", "first_life_gain")


def remember_active_actions(state, seat: str | None) -> None:
    history = state.turn_history
    if (seat is None or history is None or not state.players[seat].in_game
            or state.departed_turn_boundary_version != 1):
        return
    counts = Counter(event.kind for event in history.events
                     if event.kind in _PUBLIC_ACTIONS
                     and (event.target if event.kind == "first_life_gain" else event.actor) == seat)
    stats = state.players[seat].stats
    if counts:
        stats[_LAST_ACTIONS] = dict(sorted(counts.items()))
    else:
        stats.pop(_LAST_ACTIONS, None)


def last_turn_action_count(state, seat: str, kind: str) -> int:
    if kind not in _PUBLIC_ACTIONS:
        raise ValueError("Unsupported last-turn action")
    count = state.players[seat].stats.get(_LAST_ACTIONS, {}).get(kind, 0)
    if type(count) is not int or count < 0:
        raise ValueError("Invalid last-turn action count")
    return count


def departed_last_turn_players(state) -> frozenset[str]:
    return frozenset(seat for seat, player in state.players.items()
                     if not player.in_game and _LAST_ACTIONS in player.stats)


def expire_last_turn(state, seat: str) -> None:
    if not state.players[seat].in_game:
        state.players[seat].stats.pop(_LAST_ACTIONS, None)
