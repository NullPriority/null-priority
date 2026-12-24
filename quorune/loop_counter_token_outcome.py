"""Verify a public counter placement and token creation at a recurring trigger."""

from collections.abc import Mapping
from copy import copy, deepcopy
from types import SimpleNamespace

from .counter_state import CounterChange, commit_counter_changes, plan_counter_changes
from .zone_transitions import ZoneTransitionOwner
from dataclasses import dataclass, replace

from .loop_transcript import public_effect_events, state_changed_outside
from .model import GameState

COUNTER_TOKEN_EVENTS = frozenset({"priority.pass", "counter.add", "stack.resolve", "stack.trigger", "token.create"})


@dataclass(frozen=True, slots=True)
class CounterTokenOutcome:
    token_name: str
    counter: str


def _matching_trigger(before, old, new, token) -> bool:
    prior = next((card for card in before.cards.values() if card.ref == old.context.get("card")), None)
    if (prior is None or not prior.is_token or prior.zone != "battlefield" or token.zone != "battlefield"
            or not token.is_token or token.face_down or token.phased_out or token.is_commander
            or replace(token, object_id=prior.object_id, ref=prior.ref, oracle_id=prior.oracle_id,
                       zone_timestamp=prior.zone_timestamp, acquired_control_timestamp=prior.acquired_control_timestamp) != prior):
        return False
    context = deepcopy(new.context)
    copied = context.get("copiable_snapshot")
    if (context.get("card") != token.ref or context.get("card_object_identity") != token.logical_object_id
            or not isinstance(copied, Mapping) or copied.get("oracle_id") != token.oracle_id
            or not isinstance(copied.get("annotations"), Mapping)
            or copied["annotations"].get("copied_from") != token.object_id
            or not token.oracle_id.startswith("custom-token:")):
        return False
    context["card"] = prior.ref
    context["card_object_identity"] = prior.logical_object_id
    copied["oracle_id"] = prior.oracle_id
    copied["annotations"]["copied_from"] = prior.object_id
    return replace(new, stack_id=old.stack_id, ref=old.ref, context=context) == old


def advance_counter_token_clock(engine, target) -> int:
    """Commit one ordinary placement before reserving the following token stamp."""
    change = CounterChange("permanent", target.object_id, "+1/+1", 1,
                           "battlefield", target.logical_object_id)
    commit_counter_changes(engine, plan_counter_changes(engine, (change,)))
    return ZoneTransitionOwner(engine).next_timestamp()


def _matches_placement(before, target, latest, clock):
    # Isolate mutable counter maps while retaining the original team and version.
    state = copy(before)
    expected = deepcopy(target)
    state.cards = {target.object_id: expected}
    try:
        stamp = advance_counter_token_clock(SimpleNamespace(state=state), expected)
    except ValueError:
        return False
    return stamp == clock and expected == latest


def public_counter_token_outcome(
    before: GameState, after: GameState, seat: str, target_id: str, journal_fields: set[str],
    trigger_witness: tuple[tuple[str, str], ...],
) -> CounterTokenOutcome | None:
    if len(before.stack) != 1 or len(after.stack) != 1 or before.players.keys() != after.players.keys():
        return None
    target = before.cards.get(target_id)
    latest = after.cards.get(target_id)
    if (target is None or latest is None or target.zone != "battlefield" or target.controller != seat
            or target.face_down or target.phased_out):
        return None
    old, new = before.stack[0], after.stack[0]
    if old.kind != "triggered_ability" or old.controller != seat or old.targets != [target.ref]:
        return None
    added = after.cards.keys() - before.cards.keys()
    if len(added) != 1 or before.cards.keys() - after.cards.keys():
        return None
    token = after.cards[next(iter(added))]
    if (token.owner != seat or token.controller != seat or not _matching_trigger(before, old, new, token)
            or not _matches_placement(before, target, latest, after.timestamp_sequence)
            or token.zone_timestamp != after.timestamp_sequence
            or token.acquired_control_timestamp != after.timestamp_sequence):
        return None
    if any(card != after.cards[key] for key, card in before.cards.items() if key != target_id):
        return None
    if state_changed_outside(before, after, journal_fields | {"cards", "players", "stack", "timestamp_sequence", "turn_history"}):
        return None
    for actor, player in before.players.items():
        prior_stats = {key: value for key, value in player.stats.items() if key != "decision_optimization"}
        zones = player.zones
        if actor == seat:
            zones = {**zones, "battlefield": [*zones["battlefield"], token.object_id]}
            turn = str(before.turn_sequence)
            totals = prior_stats.get("tokens_created_by_turn", {})
            prior_stats["tokens_created_by_turn"] = {**totals, turn: totals.get(turn, 0) + 1}
        current = after.players[actor]
        if replace(player, zones=zones, stats=prior_stats) != replace(
            current, stats={key: value for key, value in current.stats.items() if key != "decision_optimization"},
        ):
            return None

    public = public_effect_events(after.events[len(before.events):], COUNTER_TOKEN_EVENTS)
    if public is None:
        return None
    changes = [event for event in public if event.code != "priority.pass"]
    if tuple(event.code for event in changes) != (
        "counter.add", "stack.resolve", "stack.trigger", "token.create", "stack.resolve", "stack.trigger",
    ) or any(event.actor != seat for event in changes):
        return None
    placed, first_resolution, first_trigger, created, second_resolution, second_trigger = (event.details for event in changes)
    if (placed.get("object") != target.ref or placed.get("counter") != "+1/+1"
            or placed.get("requested") != 1 or placed.get("placed") != 1
            or placed.get("before") != latest.counters["+1/+1"] - 1 or placed.get("after") != latest.counters["+1/+1"]
            or created.get("objects") != [token.ref] or created.get("base_quantity") != 1
            or created.get("replacement_count") != 0 or first_resolution.get("stack") != old.ref
            or second_resolution.get("stack") != first_trigger.get("stack") or second_trigger.get("stack") != new.ref
            or tuple((row.get("source"), row.get("semantic_program")) for row in (second_trigger, first_trigger))
            != trigger_witness):
        return None
    prior_history, history = before.turn_history, after.turn_history
    if (prior_history is None or history is None or prior_history.turn_sequence != history.turn_sequence
            or history.events[:len(prior_history.events)] != prior_history.events):
        return None
    facts = tuple((fact.kind, fact.actor, fact.object_incarnation, fact.amount)
                  for fact in history.events[len(prior_history.events):])
    expected = tuple((kind, seat, target.logical_object_id, 1) for kind in (
        "creature_counters_placed", "permanent_plus_one_counters_placed", "controlled_creature_plus_one_counters_placed",
    ))
    if facts != (*expected, ("permanent_entered", seat, token.logical_object_id, 0)):
        return None
    return CounterTokenOutcome(token.printed_name, "+1/+1")
