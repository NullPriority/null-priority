"""Verify the public receipt and private zone change of an approved draw repeat."""

from collections.abc import Sequence
from dataclasses import dataclass, fields, replace

from .loop_transcript import public_effect_events, state_changed_outside
from .model import Event, GameState


DRAW_CYCLE_EVENTS = frozenset({"priority.pass", "effect.damage", "card.draw", "stack.resolve", "stack.trigger"})
_PRIVATE_DRAW_EVENTS = frozenset({"decision.response", "card.draw.private"})


@dataclass(frozen=True, slots=True)
class DrawCycleOutcome:
    target: str
    damage: int
    source: tuple[str, str]
    draw: tuple[str, str]

    def safe_repeats(self, state: GameState, seat: str) -> int:
        return min(len(state.players[seat].zones["library"]), (state.players[self.target].life - 1) // self.damage)


def public_draw_receipt(
    events: Sequence[Event], seat: str, target: str, damage_ref: str, draw_ref: str, next_ref: str,
) -> DrawCycleOutcome | None:
    effects = public_effect_events(events, DRAW_CYCLE_EVENTS, omit_passes=True, private_bookkeeping=_PRIVATE_DRAW_EVENTS)
    if effects is None:
        return None
    if (tuple(event.code for event in effects)
            != ("effect.damage", "stack.resolve", "stack.trigger", "card.draw", "stack.resolve", "stack.trigger")
            or any(event.actor != seat for event in effects)):
        return None
    damage, resolved_hit, draw, drawn, resolved_draw, next_hit = (event.details for event in effects)
    source, damage_program, draw_source, draw_program = (
        next_hit.get("source"), next_hit.get("semantic_program"), draw.get("source"), draw.get("semantic_program"),
    )
    loss = damage.get("amount")
    info = damage.get("damage_event") or {}
    if (not all(isinstance(value, str) and value for value in (source, damage_program, draw_source, draw_program))
            or damage.get("source") != source or damage.get("target") != target
            or type(loss) is not int or loss <= 0 or damage.get("assigned_amount") != loss
            or damage.get("prevented_amount") != 0 or damage.get("applied_effects")
            or info.get("target_kind") != "player" or info.get("combat") is not False
            or resolved_hit.get("stack") != damage_ref or draw.get("stack") != draw_ref
            or draw.get("event") != "damage.dealt" or resolved_draw.get("stack") != draw_ref
            or drawn.get("count") != 1 or next_hit.get("stack") != next_ref or next_hit.get("event") != "card.drawn"):
        return None
    return DrawCycleOutcome(target, loss, (source, damage_program), (draw_source, draw_program))


def public_draw_prefix_matches(
    events: Sequence[Event], seat: str, outcome: DrawCycleOutcome, damage_ref: str, draw_ref: str,
) -> bool:
    public = [event for event in events if event.code not in {"decision.response", "priority.pass"}]
    if (tuple(event.code for event in public) != ("effect.damage", "stack.resolve", "stack.trigger")
            or any(event.actor != seat or "spectator" not in event.visibility for event in public)):
        return False
    damage, resolved, trigger = (event.details for event in public)
    return (damage.get("source") == outcome.source[0] and damage.get("target") == outcome.target
            and damage.get("amount") == damage.get("assigned_amount") == outcome.damage
            and damage.get("prevented_amount") == 0 and not damage.get("applied_effects")
            and resolved.get("stack") == damage_ref and trigger.get("stack") == draw_ref
            and (trigger.get("source"), trigger.get("semantic_program")) == outcome.draw
            and trigger.get("event") == "damage.dealt")


def verify_draw_repeat(before: GameState, after: GameState, seat: str, outcome: DrawCycleOutcome, journal_fields: set[str]) -> bool:
    if (len(before.stack) != 1 or len(after.stack) != 1
            or after.timestamp_sequence != before.timestamp_sequence + 1
            or before.cards.keys() != after.cards.keys() or before.players.keys() != after.players.keys()
            or state_changed_outside(before, after, journal_fields | {
                "players", "cards", "stack", "turn_history", "timestamp_sequence",
                })):
        return False
    old, new = before.stack[0], after.stack[0]
    details = after.events[len(before.events):]
    draw = next((event for event in details if event.code == "stack.trigger"), None)
    if (old.source_object_id != new.source_object_id or old.semantic_key != new.semantic_key or draw is None
            or public_draw_receipt(details, seat, outcome.target, old.ref, draw.details["stack"], new.ref) != outcome):
        return False
    library = before.players[seat].zones["library"]
    if not library:
        return False
    drawn = library[-1]
    old_card, card = before.cards[drawn], after.cards[drawn]
    if (card.zone != "hand" or card.zone_change_counter != old_card.zone_change_counter + 1
            or card.zone_timestamp != after.timestamp_sequence
            or card.revealed_to or set(card.known_to) != set(old_card.known_to) | {seat}
            or replace(card, zone=old_card.zone, zone_change_counter=old_card.zone_change_counter,
                       zone_timestamp=old_card.zone_timestamp, known_to=old_card.known_to, revealed_to=old_card.revealed_to) != old_card
            or any(previous != after.cards[identity] for identity, previous in before.cards.items() if identity != drawn)):
        return False
    ignored_stats = {"decision_optimization"}
    for actor, player in before.players.items():
        latest = after.players[actor]
        ignored = {"zones", "draw_history"} if actor == seat else set()
        if any(getattr(player, field.name) != getattr(latest, field.name)
               for field in fields(player) if field.name not in ignored | {"life", "stats"}):
            return False
        if latest.life != player.life - (outcome.damage if actor == outcome.target else 0):
            return False
        stats = {key: value for key, value in player.stats.items() if key not in ignored_stats}
        if actor == seat:
            counts = stats.get("cards_drawn_by_turn", {})
            turn = str(before.turn_sequence)
            stats["cards_drawn_by_turn"] = {**counts, turn: counts.get(turn, 0) + 1}
            if (latest.zones != {**player.zones, "library": library[:-1], "hand": [*player.zones["hand"], drawn]}
                    or latest.draw_history[:-1] != player.draw_history or len(latest.draw_history) != len(player.draw_history) + 1
                    or latest.draw_history[-1].get("object") != card.ref
                    or latest.draw_history[-1].get("turn_sequence") != before.turn_sequence):
                return False
        if stats != {key: value for key, value in latest.stats.items() if key not in ignored_stats}:
            return False
    older, newer = before.turn_history, after.turn_history
    return (older is not None and newer is not None
            and newer.events[:len(older.events)] == older.events
            and tuple(fact.kind for fact in newer.events[len(older.events):])
            == ("crime_committed", "player_lost_life", "player_damaged", "card_drawn"))
