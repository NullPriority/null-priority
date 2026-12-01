"""Verify a repeated public life exchange at a targeted trigger boundary."""

from dataclasses import dataclass, replace

from collections.abc import Sequence

from .loop_trigger_order import pending_trigger_target_boundary
from .loop_transcript import public_effect_events, state_changed_outside
from .model import Event, GameState

LIFE_CYCLE_EVENTS = frozenset({"priority.pass", "effect.life", "stack.resolve", "stack.trigger"})


@dataclass(frozen=True, slots=True)
class LifeCycleOutcome:
    loss: int
    gain: int
    loss_trigger: tuple[str, str]
    gain_trigger: tuple[str, str]


def public_life_receipt(
    events: Sequence[Event], proposer: str, target: str, loss_on_stack: str, next_loss_on_stack: str,
) -> LifeCycleOutcome | None:
    effects = public_effect_events(events, LIFE_CYCLE_EVENTS, omit_passes=True)
    if effects is None:
        return None
    if (tuple(event.code for event in effects)
            != ("effect.life", "stack.resolve", "stack.trigger", "effect.life", "stack.resolve", "stack.trigger")
            or any(event.actor != proposer for event in effects)):
        return None
    loss, lost, gain_trigger, gain, gained, loss_trigger = (event.details for event in effects)
    loss_delta, gain_delta = loss.get("delta"), gain.get("delta")
    identities = tuple((row.get("source"), row.get("semantic_program")) for row in (loss_trigger, gain_trigger))
    if (not all(isinstance(part, str) and part for identity in identities for part in identity)
            or lost.get("stack") != loss_on_stack or loss_trigger.get("stack") != next_loss_on_stack
            or gained.get("stack") != gain_trigger.get("stack") or not gain_trigger.get("stack")
            or gain_trigger.get("event") != "life.lost" or loss_trigger.get("event") != "life.gained"
            or loss.get("player") != target or gain.get("player") != proposer
            or type(loss_delta) is not int or loss_delta >= 0 or type(gain_delta) is not int or gain_delta <= 0
            or any(row.get("replacement_journal") for row in (loss, gain))):
        return None
    return LifeCycleOutcome(-loss_delta, gain_delta, *identities)


def public_life_cycle_outcome(
    before: GameState, after: GameState, proposer: str, target: str, journal_fields: set[str],
) -> LifeCycleOutcome | None:
    if len(before.stack) != 1 or len(after.stack) != 1:
        return None
    old, new = before.stack[0], after.stack[0]
    at_choice = pending_trigger_target_boundary(before, proposer)
    if (old.kind != "triggered_ability" or old.controller != proposer
            or (not at_choice and old.targets != [target])
            or (at_choice and not pending_trigger_target_boundary(after, proposer))
            or replace(new, stack_id=old.stack_id, ref=old.ref) != old):
        return None
    result = public_life_receipt(after.events[len(before.events):], proposer, target, old.ref, new.ref)
    if result is None:
        return None
    loss_delta, gain_delta = -result.loss, result.gain
    if before.players.keys() != after.players.keys() or state_changed_outside(before, after, journal_fields | {"players", "stack", "turn_history"}):
        return None
    for seat, player in before.players.items():
        latest = after.players[seat]
        delta = loss_delta if seat == target else gain_delta if seat == proposer else 0
        if latest.life != player.life + delta or (player.in_game and latest.life <= 0):
            return None
        if replace(latest, life=player.life, stats={
            key: value for key, value in latest.stats.items() if key != "decision_optimization"
        }) != replace(player, stats={
            key: value for key, value in player.stats.items() if key != "decision_optimization"
        }):
            return None
    old_history, new_history = before.turn_history, after.turn_history
    if (old_history is None or new_history is None or old_history.turn_sequence != new_history.turn_sequence
            or new_history.events[:len(old_history.events)] != old_history.events):
        return None
    facts = tuple((fact.kind, fact.actor, fact.target, fact.target_kind, fact.amount)
                  for fact in new_history.events[len(old_history.events):])
    life_facts = (("player_lost_life", None, target, "player", -loss_delta),
                  ("player_gained_life", None, proposer, "player", gain_delta))
    crime = ("crime_committed", proposer, old.stack_id if at_choice else new.stack_id, "stack_object", 1)
    if facts not in (life_facts, (crime, *life_facts) if at_choice else (*life_facts, crime)):
        return None
    sources = (before.cards.get(old.source_object_id), next(
        (card for card in before.cards.values() if card.ref == result.gain_trigger[0]), None,
    ))
    if (any(card is None or card.zone != "battlefield" or card.face_down or card.phased_out for card in sources)
            or (sources[0].ref, old.semantic_key) != result.loss_trigger):
        return None
    return result
