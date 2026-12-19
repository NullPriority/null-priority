"""Verify a repeat whose only gameplay output is public battlefield tokens."""

from dataclasses import dataclass, fields, replace
from typing import Any

from .loop_entry_ping import EntryPing, observed_entry_ping
from .model import CardInstance, DelayedTrigger, GameState
from .util import stable_json


TOKEN_CYCLE_EVENTS = frozenset({
    "priority.pass", "stack.activate", "stack.resolve", "stack.trigger",
    "token.create", "trigger.delayed.created", "semantic.option.chosen",
    "permanent.tap", "permanent.untap",
})
_OUTPUT_FIELDS = frozenset({
    "cards", "players", "delayed_triggers", "turn_history", "timestamp_sequence",
    "action_opportunities", "capabilities", "events", "event_sequence",
    "opportunity_sequence", "pending_decision", "priority_epoch", "ref_counters", "revision",
})


@dataclass(frozen=True, slots=True)
class TokenCycleOutcome:
    names: tuple[str, ...]
    signature: str
    ping: EntryPing | None = None


def _token_cleanup(trigger: DelayedTrigger, tokens: dict[str, CardInstance], seat: str, turn: int) -> bool:
    members = trigger.referred_object_ids
    if (trigger.controller != seat or not trigger.once or not trigger.active or trigger.created_turn_sequence != turn
            or trigger.event_kind != "step.begin" or trigger.condition != {"phase": "ending", "step": "end_step"}
            or not members or not set(members).issubset(tokens)):
        return False
    context = trigger.stack_template.get("context", {})
    effects = context.get("dynamic_effects")
    if (not isinstance(effects, list) or len(effects) != 1 or set(context) != {"dynamic_effects"}
            or set(trigger.stack_template) != {"label", "context"}):
        return False
    movement = effects[0]
    targets = [{"card": tokens[ref].ref, "expected_zone_change_counter": tokens[ref].zone_change_counter,
                "expected_object_identity": tokens[ref].logical_object_id} for ref in members]
    return movement in (
        {"op": "move_if_in_zone", "cards": targets, "from": "battlefield", "destination": "exile"},
        {"op": "move_if_in_zone", "cards": targets, "from": "battlefield", "destination": "graveyard",
         "transition_kind": "sacrifice", "required_controller": seat},
    )


def token_cycle_outcome(
    before: GameState, after: GameState, seat: str, *, ping: EntryPing | None = None,
) -> TokenCycleOutcome | None:
    events = after.events[len(before.events):]
    allowed = TOKEN_CYCLE_EVENTS | {"effect.damage"} if ping is not None else TOKEN_CYCLE_EVENTS
    if ping is not None and observed_entry_ping(before, after, seat) != ping:
        return None
    if any(event.code != "decision.response" and (
        event.code not in allowed or "spectator" not in event.visibility
    ) for event in events):
        return None
    if any(getattr(before, entry.name) != getattr(after, entry.name)
           for entry in fields(before) if entry.name not in _OUTPUT_FIELDS):
        return None
    for ref, card in before.cards.items():
        current = after.cards.get(ref)
        if current == card:
            continue
        if (current is None or card.zone != "battlefield"
                or current.annotations.get("last_permanent_activation") != [card.logical_object_id, after.turn_sequence]
                or replace(current, annotations={
                    k: v for k, v in current.annotations.items() if k != "last_permanent_activation"
                }) != replace(card, annotations={
                    k: v for k, v in card.annotations.items() if k != "last_permanent_activation"
                })):
            return None
    old_board = before.players[seat].zones["battlefield"]
    new_board = after.players[seat].zones["battlefield"]
    added = new_board[len(old_board):]
    if (not added or new_board[:len(old_board)] != old_board or len(set(added)) != len(added)
            or set(added) != after.cards.keys() - before.cards.keys()):
        return None
    tokens = [after.cards[ref] for ref in added]
    if any(not card.is_token or card.face_down or card.phased_out or card.zone != "battlefield"
           or card.owner != seat or card.controller != seat for card in tokens):
        return None
    creations = [ref for event in events if event.code == "token.create" and event.actor == seat
                 for ref in event.details.get("objects", [])]
    if creations != [card.ref for card in tokens]:
        return None
    if before.players.keys() != after.players.keys():
        return None
    for player_seat, previous in before.players.items():
        current = after.players[player_seat]
        zones = {**current.zones, "battlefield": old_board} if player_seat == seat else current.zones
        previous_stats = {k: v for k, v in previous.stats.items() if k != "decision_optimization"}
        current_stats = {k: v for k, v in current.stats.items() if k != "decision_optimization"}
        if player_seat == seat:
            previous_totals = previous_stats.pop("tokens_created_by_turn", {})
            current_totals = current_stats.pop("tokens_created_by_turn", {})
            turn = str(before.turn_sequence)
            if current_totals != {**previous_totals, turn: previous_totals.get(turn, 0) + len(tokens)}:
                return None
        damage = ping.amount if ping is not None and player_seat in ping.opponents else 0
        if replace(current, zones=zones, stats=current_stats, life=current.life + damage) != replace(previous, stats=previous_stats):
            return None

    old_history, history = before.turn_history, after.turn_history
    if (old_history is None or history is None or old_history.turn_sequence != history.turn_sequence
            or history.events[:len(old_history.events)] != old_history.events):
        return None
    facts = history.events[len(old_history.events):]
    entries, damage_facts = facts[:len(tokens)], facts[len(tokens):]
    if (len(entries) != len(tokens)
            or any(fact.kind != "permanent_entered" or fact.actor != seat or not fact.token for fact in entries)
            or {fact.object_incarnation for fact in entries} != {token.logical_object_id for token in tokens}):
        return None
    if ping is None:
        if damage_facts:
            return None
    else:
        source = next(card for card in before.cards.values() if card.ref == ping.source)
        if not ping.matches_facts(damage_facts, seat, source.logical_object_id):
            return None

    old_delayed = before.delayed_triggers
    if after.delayed_triggers[:len(old_delayed)] != old_delayed:
        return None
    delayed = after.delayed_triggers[len(old_delayed):]
    by_id = {card.object_id: card for card in tokens}
    if len(delayed) > len(tokens) or any(not _token_cleanup(trigger, by_id, seat, before.turn_sequence)
                                        for trigger in delayed):
        return None
    if after.timestamp_sequence < before.timestamp_sequence:
        return None

    identities: dict[str, str] = {}
    for index, token in enumerate(tokens):
        identities[token.ref] = f"$token-{index}"
        identities[token.object_id] = f"$object-{index}"
        identities[token.logical_object_id] = f"$incarnation-{index}"
    for index, trigger in enumerate(delayed):
        identities[trigger.ref] = f"$delay-{index}"
        identities[trigger.trigger_id] = f"$trigger-{index}"

    def normalize(value: Any) -> Any:
        if isinstance(value, str):
            return identities.get(value, value)
        if isinstance(value, dict):
            return {identities.get(key, key): normalize(child) for key, child in value.items()}
        if isinstance(value, (tuple, list)):
            return [normalize(child) for child in value]
        return value

    token_rows = [token.to_dict() for token in tokens]
    for row in token_rows:
        row["zone_timestamp"] -= before.timestamp_sequence
        if "acquired_control_timestamp" in row:
            row["acquired_control_timestamp"] -= before.timestamp_sequence
    signature = stable_json(normalize({
        "tokens": token_rows, "delayed": [trigger.to_dict() for trigger in delayed],
        "facts": [fact.to_dict() for fact in facts],
        "timestamps": after.timestamp_sequence - before.timestamp_sequence,
        "references": {key: after.ref_counters.get(key, 0) - before.ref_counters.get(key, 0)
                       for key in before.ref_counters.keys() | after.ref_counters.keys()
                       if key != "decision" and after.ref_counters.get(key, 0) != before.ref_counters.get(key, 0)},
    }))
    return TokenCycleOutcome(tuple(token.printed_name for token in tokens), signature, ping)
