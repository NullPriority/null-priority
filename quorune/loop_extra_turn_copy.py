"""Verify a witnessed paid copy that queues a turn while retaining the original spell."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from .mana import MANA_COLORS
from .loop_transcript import public_effect_events, state_changed_outside
from .model import Event, GameState


EXTRA_TURN_COPY_EVENTS = frozenset({
    "priority.pass", "mana.remaining", "stack.activate", "stack.copy", "stack.resolve", "turn.extra.scheduled", "state.objects_ceased",
})


@dataclass(frozen=True, slots=True)
class ExtraTurnCopy:
    source: str
    ability: str
    original: str
    target: str
    payment: tuple[tuple[str, int], ...]

    def safe_repeats(self, state: GameState, seat: str) -> int:
        mana = state.players[seat].mana_pool
        return min(mana[color] // amount for color, amount in self.payment)


def _copy_effects(events: Sequence[Event]) -> list[Event]:
    return [event for event in events if event.code not in {"decision.response", "priority.pass", "mana.remaining"}]


def public_extra_turn_copy(events: Sequence[Event], seat: str) -> ExtraTurnCopy | None:
    public = public_effect_events(events, EXTRA_TURN_COPY_EVENTS, omit_passes=True)
    if public is None:
        return None
    public = [event for event in public if event.code != "mana.remaining"]
    if tuple(event.code for event in public) != (
        "stack.activate", "stack.copy", "stack.resolve", "turn.extra.scheduled", "stack.resolve", "state.objects_ceased",
    ) or any(event.actor != seat for event in (*public[:3], public[4])):
        return None
    activation, copy, resolved_ability, turn, resolved_copy, ceased = (event.details for event in public)
    targets = copy.get("targets")
    mana = activation.get("payment")
    source, ability, original = activation.get("source"), activation.get("ability"), copy.get("source_stack")
    if (not all(isinstance(ref, str) and ref for ref in (source, ability, original))
            or not isinstance(targets, list) or len(targets) != 1 or not isinstance(targets[0], str)
            or not isinstance(mana, dict) or not mana
            or any(color not in MANA_COLORS or type(value) is not int or value < 1 for color, value in mana.items())
            or activation.get("targets") != [original] or activation.get("from") != "battlefield"
            or any(activation.get(key) for key in ("modes", "mana_sources", "life_paid", "energy_paid", "source_counter_cost"))
            or activation.get("stack") != resolved_ability.get("stack") or resolved_ability.get("effects") != []
            or copy.get("copy_stack") != resolved_copy.get("stack") or resolved_copy.get("destination") != "graveyard"
            or resolved_copy.get("effects") != [{"op": "extra_turn", "player": "$target.0", "source": "$source"}]
            or not isinstance(turn.get("source"), str) or not isinstance(turn.get("turn"), str)
            or ceased.get("objects") != [{"object": turn["source"], "kind": "spell_copy", "zone": "graveyard"}]):
        return None
    return ExtraTurnCopy(source, ability, original, targets[0], tuple(
        (color, mana[color]) for color in MANA_COLORS if color in mana
    ))


def extra_turn_copy_pass_bounds(events: Sequence[Event]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    activation, copied, resolved, queued, _, _ = _copy_effects(events)
    return (activation.event_id, resolved.event_id), (copied.event_id, queued.event_id)


def witnessed_extra_turn_copy(
    state: GameState, seat: str,
) -> tuple[ExtraTurnCopy, tuple[Sequence[Event], Sequence[Event]]] | None:
    if len(state.stack) != 1 or not any(event.code == "turn.extra.scheduled" for event in state.events[-42:]):
        return None
    original = state.stack[0]
    history = state.events[-120:]
    starts = [index for index, event in enumerate(history) if event.code == "stack.activate"]
    if len(starts) < 2:
        return None
    first, last = starts[-2:]
    earlier, latest = history[first:last], history[last:]
    result = public_extra_turn_copy(latest, seat)
    if (result is None or public_extra_turn_copy(earlier, seat) != result
            or original.kind != "spell" or original.controller != seat or original.ref != result.original
            or original.targets != [result.target] or result.target not in state.active_seats()
            or not any(card.ref == result.source and card.zone == "battlefield" and card.controller == seat
                       and not card.face_down and not card.phased_out for card in state.cards.values())):
        return None
    return result, (earlier, latest)


def verify_extra_turn_copy(before: GameState, after: GameState, seat: str, outcome: ExtraTurnCopy, journal_fields: set[str]) -> bool:
    events = after.events[len(before.events):]
    if (public_extra_turn_copy(events, seat) != outcome or before.stack != after.stack
            or after.extra_turns[1:] != before.extra_turns or len(after.extra_turns) != len(before.extra_turns) + 1
            or before.players.keys() != after.players.keys() or not before.cards.keys() <= after.cards.keys()
            or state_changed_outside(before, after, journal_fields | {
                "players", "cards", "extra_turns", "timestamp_sequence",
                })):
        return False
    turn_log = next(event for event in events if event.code == "turn.extra.scheduled")
    turn = after.extra_turns[0]
    if (turn.player != outcome.target or turn.turn_id != turn_log.details["turn"] or turn_log.actor != outcome.target):
        return False
    new = after.cards.keys() - before.cards.keys()
    if len(new) != 1 or any(card != after.cards[key] for key, card in before.cards.items()):
        return False
    copy_id, = new
    copy = after.cards[copy_id]
    if copy.ref != turn_log.details["source"] or copy.zone != "outside" or not copy.is_spell_copy:
        return False
    payment = dict(outcome.payment)
    for actor, player in before.players.items():
        latest = after.players[actor]
        if replace(latest, stats=player.stats, mana_pool=player.mana_pool) != player:
            return False
        if any(latest.mana_pool[color] != amount - (payment.get(color, 0) if actor == seat else 0)
               for color, amount in player.mana_pool.items()):
            return False
        if {key: value for key, value in player.stats.items() if key != "decision_optimization"} != {
            key: value for key, value in latest.stats.items() if key != "decision_optimization"
        }:
            return False
    return True
