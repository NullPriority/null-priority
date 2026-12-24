"""Validate native, public damage sustained by a life-gain counter trigger."""

from dataclasses import dataclass, fields, replace
from typing import Sequence

from .loop_transcript import public_effect_events, state_changed_outside
from .model import Event, GameState


RECHARGE_CYCLE_EVENTS = frozenset({
    "priority.pass", "stack.activate", "damage.lifelink", "effect.damage",
    "stack.resolve", "stack.trigger", "counter.add",
})


@dataclass(frozen=True, slots=True)
class RechargeCycleOutcome:
    source: str
    ability: str
    trigger: str
    program: str
    target: str
    damage: int
    gain: int
    counter: str
    count: int


def public_recharge_receipt(events: Sequence[Event], seat: str) -> RechargeCycleOutcome | None:
    effects = public_effect_events(events, RECHARGE_CYCLE_EVENTS, omit_passes=True)
    if effects is None:
        return None
    if (tuple(event.code for event in effects) != (
        "stack.activate", "damage.lifelink", "effect.damage", "stack.resolve",
        "stack.trigger", "counter.add", "stack.resolve",
    ) or any(event.actor != seat for event in effects)):
        return None
    activation, lifelink, damage, hit, trigger, placement, recharge = (event.details for event in effects)
    source, ability = activation.get("source"), activation.get("ability")
    target, loss, gain = damage.get("target"), damage.get("amount"), lifelink.get("amount")
    trigger_source, program = trigger.get("source"), trigger.get("semantic_program")
    cost = activation.get("source_counter_cost") or {}
    counter, count = cost.get("counter_name"), cost.get("amount")
    facts = damage.get("damage_event") or {}
    if (not all(isinstance(value, str) and value for value in
                (source, ability, target, trigger_source, program, counter))
            or not all(type(value) is int and value > 0 for value in (loss, gain, count))
            or gain != loss or lifelink.get("player") != seat or lifelink.get("source") != source
            or target == seat or damage.get("source") != source or damage.get("assigned_amount") != loss
            or damage.get("prevented_amount") != 0 or damage.get("applied_effects")
            or facts.get("target_kind") != "player" or facts.get("combat") is not False
            or activation.get("targets") != [target] or activation.get("from") != "battlefield"
            or any(activation.get(key) for key in ("payment", "mana_sources", "cost_objects", "modes", "life_paid", "energy_paid"))
            or hit.get("stack") != activation.get("stack") or recharge.get("stack") != trigger.get("stack")
            or trigger.get("event") != "life.gained" or placement.get("source") != trigger_source
            or placement.get("object") != source or placement.get("counter") != counter
            or placement.get("placed") != count or placement.get("requested") != count):
        return None
    return RechargeCycleOutcome(source, ability, trigger_source, program, target, loss, gain, counter, count)


def verify_recharge_cycle(
    before: GameState, after: GameState, seat: str, outcome: RechargeCycleOutcome, journal_fields: set[str],
) -> bool:
    counter_ts_v2 = getattr(after, "keyword_counter_timestamp_version", None) == 2
    ignored = journal_fields | {"players", "turn_history"}
    if counter_ts_v2:
        ignored |= {"cards", "timestamp_sequence"}
    if (before.stack or after.stack or before.players.keys() != after.players.keys()
            or public_recharge_receipt(after.events[len(before.events):], seat) != outcome
            or state_changed_outside(before, after, ignored)):
        return False
    if counter_ts_v2:
        if (before.cards.keys() != after.cards.keys()
                or after.timestamp_sequence != before.timestamp_sequence + 1):
            return False
        changed = 0
        for object_id, card in before.cards.items():
            latest = after.cards[object_id]
            if latest == card:
                continue
            if (card.ref != outcome.source
                    or latest.keyword_counter_timestamps.keys() != card.keyword_counter_timestamps.keys()
                    or any(
                        stamp != card.keyword_counter_timestamps[name]
                        if name != outcome.counter
                        else not (before.timestamp_sequence < stamp <= after.timestamp_sequence)
                        for name, stamp in latest.keyword_counter_timestamps.items()
                    )
                    or replace(latest, keyword_counter_timestamps=card.keyword_counter_timestamps) != card):
                return False
            changed += 1
        if changed != 1:
            return False
    for player_seat, player in before.players.items():
        latest = after.players[player_seat]
        delta = outcome.gain if player_seat == seat else -outcome.damage if player_seat == outcome.target else 0
        if latest.life != player.life + delta or (player.in_game and latest.life <= 0):
            return False
        if replace(latest, life=player.life, stats={
            key: value for key, value in latest.stats.items() if key != "decision_optimization"
        }) != replace(player, stats={key: value for key, value in player.stats.items() if key != "decision_optimization"}):
            return False
    old, new = before.turn_history, after.turn_history
    return (old is not None and new is not None
            and new.events[:len(old.events)] == old.events
            and all(getattr(old, field.name) == getattr(new, field.name) for field in fields(old) if field.name != "events"))
