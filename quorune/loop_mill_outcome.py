"""Verify one native library-to-graveyard repeat without exposing future cards."""

from dataclasses import dataclass, replace

from .loop_transcript import public_effect_events, state_changed_outside
from .model import Event, GameState


MILL_CYCLE_EVENTS = frozenset({"priority.pass", "effect.life", "stack.trigger", "stack.resolve", "card.mill"})
_MILL_CYCLE_FACTS = {"player_lost_life", "player_gained_life", "card_arrived_graveyard", "card_milled_graveyard"}


@dataclass(frozen=True, slots=True)
class MillCycleOutcome:
    target: str
    count: int
    loss: int
    gain: int
    drain: tuple[str, str]
    mill: tuple[str, str]

    def safe_repeats(self, state: GameState) -> int:
        player = state.players[self.target]
        return max(0, min(len(player.zones["library"]) // self.count, (player.life - 1) // self.loss))


def _rules_stats(stats):
    return {key: value for key, value in stats.items() if key != "decision_optimization"}


def mill_choice_boundary(state: GameState, seat: str) -> bool:
    pending = state.pending_decision
    if (state.priority_player is not None or pending is None or pending.kind != "semantic.choice"
            or pending.actors != [seat] or not state.stack):
        return False
    top = state.stack[-1]
    context = pending.payload_by_actor.get(seat, {})
    return (top.kind == "triggered_ability" and top.controller == seat and top.context.get("currently_resolving") is True
            and context.get("operation") == "offer_optional_effect" and context.get("stack") == top.ref)


def public_mill_receipt(
    events: list[Event], proposer: str, drain_ref: str, new_refs: tuple[str, ...],
    *, pending_drain: tuple[str, str] | None = None,
) -> tuple[MillCycleOutcome, tuple[str, ...]] | None:
    public = public_effect_events(events, MILL_CYCLE_EVENTS)
    if public is None:
        return None
    relevant = [event for event in public if event.code != "priority.pass"]
    codes = ("effect.life", "effect.life", "stack.resolve", "stack.trigger", "card.mill", "stack.resolve")
    if pending_drain is None:
        codes += ("stack.trigger", "stack.trigger")
    if tuple(event.code for event in relevant) != codes or any(event.actor != proposer for event in relevant):
        return None
    loss_event, gain_event, drain_resolve, mill_trigger, milling, mill_resolve, *drain_triggers = relevant
    info = milling.details
    target, count = info.get("player"), info.get("count")
    refs = info.get("objects")
    if (not isinstance(target, str) or target == proposer or count != 2 or not isinstance(refs, list)
            or len(refs) != count or any(not isinstance(ref, str) or not ref for ref in refs) or len(set(refs)) != count):
        return None
    loss, gain = loss_event.details.get("delta"), gain_event.details.get("delta")
    if (type(loss) is not int or type(gain) is not int or loss >= 0 or gain <= 0 or loss_event.details.get("player") != target
            or gain_event.details.get("player") != proposer
            or any(event.details.get("replacement_journal") for event in (loss_event, gain_event))):
        return None
    if drain_resolve.details.get("stack") != drain_ref or mill_resolve.details.get("stack") != mill_trigger.details.get("stack"):
        return None
    drain = (pending_drain if pending_drain is not None else
             (drain_triggers[0].details.get("source"), drain_triggers[0].details.get("semantic_program")))
    mill = mill_trigger.details.get("source"), mill_trigger.details.get("semantic_program")
    if (any(not isinstance(value, str) or not value for value in (*drain, *mill)) or mill == drain
            or (pending_drain is None and {event.details.get("stack") for event in drain_triggers} != set(new_refs))
            or any((event.details.get("source"), event.details.get("semantic_program")) != drain
                   for event in drain_triggers)):
        return None
    return MillCycleOutcome(target, count, -loss, gain, drain, mill), tuple(refs)


def public_mill_cycle_outcome(
    before: GameState, after: GameState, proposer: str, journal_fields: set[str],
) -> MillCycleOutcome | None:
    if not before.stack or len(after.stack) != len(before.stack) + 1 or after.stack[:-2] != before.stack[:-1]:
        return None
    old = before.stack[-1]
    if old.kind != "triggered_ability" or old.controller != proposer or old.targets or old.modes:
        return None
    receipt = public_mill_receipt(after.events[len(before.events):], proposer, old.ref,
                                  tuple(item.ref for item in after.stack[-2:]))
    if receipt is None:
        return None
    outcome, refs = receipt
    target, count, loss, gain = outcome.target, outcome.count, outcome.loss, outcome.gain
    if target not in before.active_seats():
        return None
    library = before.players[target].zones["library"]
    milled = list(reversed(library[-count:]))
    if (len(milled) != count or before.cards.keys() != after.cards.keys()
            or refs != tuple(after.cards[oid].ref for oid in milled)):
        return None
    old_source = before.cards.get(old.source_object_id)
    if (old_source is None or old_source.zone != "battlefield" or old_source.face_down or old_source.phased_out
            or (old_source.ref, old.semantic_key) != outcome.drain):
        return None
    for item in after.stack[-2:]:
        if (item.kind != old.kind or item.controller != proposer or item.semantic_key != outcome.drain[1]
                or item.source_object_id != old.source_object_id or item.targets or item.modes
                or item.context.get("owner") != target):
            return None
    moved = set(milled)
    active = set(before.active_seats())
    for oid, card in before.cards.items():
        latest = after.cards[oid]
        if oid not in moved:
            if card != latest:
                return None
        elif (card.zone != "library" or latest.zone != "graveyard" or card.is_commander
              or latest.zone_timestamp != after.timestamp_sequence
              or latest.zone_change_counter != card.zone_change_counter + 1 or latest.face_down
              or card.owner != target or latest.owner != target or not active.issubset(latest.known_to)
              or replace(latest, zone=card.zone, zone_change_counter=card.zone_change_counter,
                         zone_timestamp=card.zone_timestamp, known_to=card.known_to, revealed_to=card.revealed_to) != card):
            return None
    for seat, player in before.players.items():
        latest = after.players[seat]
        expected_life = player.life + (gain if seat == proposer else -loss if seat == target else 0)
        zones = player.zones
        if seat == target:
            zones = {**zones, "library": library[:-count], "graveyard": [*zones["graveyard"], *milled]}
        if (latest.life != expected_life or (seat in active and latest.life <= 0) or latest.zones != zones
                or replace(latest, life=player.life, zones=player.zones, stats=_rules_stats(latest.stats))
                != replace(player, stats=_rules_stats(player.stats))):
            return None
    history, latest = before.turn_history, after.turn_history
    if (history is None or latest is None or replace(latest, events=latest.events[:len(history.events)]) != history
            or any(fact.kind not in _MILL_CYCLE_FACTS for fact in latest.events[len(history.events):])):
        return None
    ignored = journal_fields | {"cards", "players", "stack", "timestamp_sequence", "turn_history"}
    if (after.timestamp_sequence != before.timestamp_sequence + 1
            or state_changed_outside(before, after, ignored)):
        return None
    return outcome
