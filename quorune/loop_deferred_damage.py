"""Recognize fixed public damage while leaving a witnessed stack suffix unresolved."""

from dataclasses import dataclass, replace

from .loop_transcript import public_effect_events, state_changed_outside


_EVENTS = frozenset({
    "priority.pass", "stack.activate", "stack.resolve", "stack.trigger", "effect.damage",
    "counter.add", "counter.remove", "counter.removed", "zone.move", "replacement.apply",
})


@dataclass(frozen=True, slots=True)
class DeferredDamage:
    amount: int
    pending: tuple[tuple[str, str, tuple[str, ...]], ...]
    queued_amount: int = 0


def _fixed_damage_amount(engine, item):
    program = engine.semantics.get(item.semantic_key)
    if (program is None or program.event != "activate" or program.active_zone != "battlefield"
            or program.event_condition or program.trigger_limit or len(program.effects) != 1
            or not engine.semantic_program_is_current_trusted(program)):
        return 0
    effect = program.effects[0]
    amount = effect.get("amount")
    if type(amount) is int and amount > 0 and effect == {
        "op": "damage", "source": "$source", "target": "$target.0", "amount": amount,
    }:
        return amount
    return 0


def deferred_damage_outcome(before, after, proposer, target, journal_fields, *, engine=None):
    """Require stable gameplay state except witnessed damage, reentry, and public stack growth."""
    if (before.stack != after.stack[:len(before.stack)]
            or before.cards.keys() != after.cards.keys()
            or before.players.keys() != after.players.keys()
            or state_changed_outside(before, after, journal_fields | {
                "stack", "cards", "players", "turn_history", "timestamp_sequence",
            })):
        return None
    suffix = after.stack[len(before.stack):]
    if not suffix:
        return None
    pending = []
    queued = 0
    queued_sources = set()
    for item in suffix:
        source = before.cards.get(item.source_object_id)
        if (source is None or source.zone != "battlefield" or source.face_down or source.phased_out
                or item.kind != "activated_ability" or item.controller != proposer or item.modes
                or not item.semantic_key or source.logical_object_id != item.context.get("source_logical_object_id")):
            return None
        if item.targets:
            if engine is None or item.targets != [target] or not (hit := _fixed_damage_amount(engine, item)):
                return None
            queued += hit
            queued_sources.add(source.object_id)
        elif source != after.cards[source.object_id]:
            return None
        pending.append((source.object_id, item.semantic_key, tuple(item.targets)))

    events = public_effect_events(after.events[len(before.events):], _EVENTS, omit_passes=True)
    if events is None:
        return None
    damage = [event for event in events if event.code == "effect.damage"]
    if len(damage) > 1 or (not damage and not queued):
        return None
    amount = 0
    if damage:
        event, = damage
        amount = event.details.get("amount")
        if event.actor != proposer or event.details.get("target") != target or type(amount) is not int or amount < 1:
            return None
    announcements = {event.details.get("stack") for event in events
                     if event.code == "stack.activate" and event.actor == proposer}
    if any(item.ref not in announcements for item in suffix):
        return None

    returned = set()
    counter_ts_v2 = getattr(after, "keyword_counter_timestamp_version", None) == 2
    for object_id, card in before.cards.items():
        current = after.cards[object_id]
        if current == card:
            continue
        stamps_ok = current.keyword_counter_timestamps == card.keyword_counter_timestamps or (
            counter_ts_v2
            and current.keyword_counter_timestamps.keys() == card.keyword_counter_timestamps.keys()
            and all(
                before.timestamp_sequence < stamp <= after.timestamp_sequence
                for stamp in current.keyword_counter_timestamps.values()
            )
        )
        if (card.zone != "battlefield" or card.controller != proposer or card.owner != proposer
                or card.face_down or card.phased_out or card.is_token or card.attached_to or card.attachments
                or current.zone_change_counter != card.zone_change_counter + 2
                or not stamps_ok
                or replace(current, zone_change_counter=card.zone_change_counter, zone_timestamp=card.zone_timestamp,
                           acquired_control_timestamp=card.acquired_control_timestamp,
                           acquired_control_turn_count=card.acquired_control_turn_count,
                           entered_battlefield_turn_sequence=card.entered_battlefield_turn_sequence,
                           has_left_battlefield=card.has_left_battlefield,
                           keyword_counter_timestamps=card.keyword_counter_timestamps) != card):
            return None
        returned.add(object_id)
    step = 3 if counter_ts_v2 else 2
    if (not returned or not queued_sources <= returned
            or after.timestamp_sequence != before.timestamp_sequence + step * len(returned)):
        return None
    for seat, player in before.players.items():
        current = after.players[seat]
        expected = player.life - (amount if seat == target else 0)
        if current.life != expected or (player.in_game and current.life <= 0):
            return None
        zones = dict(current.zones)
        if seat == proposer:
            if (set(zones["battlefield"]) != set(player.zones["battlefield"])
                    or [ref for ref in zones["battlefield"] if ref not in returned]
                    != [ref for ref in player.zones["battlefield"] if ref not in returned]):
                return None
            zones["battlefield"] = player.zones["battlefield"]
        if replace(current, life=player.life, zones=zones, stats={
            key: value for key, value in current.stats.items() if key != "decision_optimization"
        }) != replace(player, stats={
            key: value for key, value in player.stats.items() if key != "decision_optimization"
        }):
            return None
    return DeferredDamage(amount, tuple(pending), queued)


DEFERRED_RETURN_WINDOW = "before-deferred-return"


def deferred_damage_steps(steps, *, queued=False):
    actions = tuple(
        (step.offer.get("source"), str(step.offer.get("label") or "Activate the demonstrated ability."), None)
        for step in steps if step.offer.get("action") == "activate"
    )
    if queued:
        actions += (("", "Before the creature returns from the graveyard", DEFERRED_RETURN_WINDOW),)
    return actions + (("", "Leave the newly queued abilities on the stack.", None),)


def walk_deferred_return_window(session, pattern, at_window):
    """Play only the demonstrated announcements before the held return priority."""
    from .loop_shortcut import _actions, _demonstrated_payload
    from .turn_priority_model import PriorityWindowHolds

    if pattern.outcome is None or not pattern.outcome.queued_amount:
        return False
    activations = [step for step in pattern.steps if step.offer.get("action") == "activate"]
    if (len(activations) < 2 or any(step.seat != pattern.proposer for step in activations)
            or set(activations[-1].choices) != {"cost_cards"}):
        return False

    state = session.state
    older_stack = tuple(state.stack)
    seats = tuple(state.active_seats())
    preserve = {seat: PriorityWindowHolds((), True) for seat in seats}
    for index, proposed in enumerate(activations):
        candidate = next((offer for offer in _actions(session, proposed.seat)
                          if offer.get("id") == proposed.action_id), None)
        if candidate is None or _demonstrated_payload(candidate) != _demonstrated_payload(proposed.offer):
            return False
        # The sacrifice produces the named response window. Retain every
        # real priority grant there so ordinary auto-pass cannot cross it.
        holds = preserve if index == len(activations) - 1 else {}
        if not session.act(
            f"pilot:{proposed.seat}", {"action_id": proposed.action_id, "choices": proposed.choices},
            priority_window_holds=holds,
        ).ok:
            return False
    state = session.state
    additions = state.stack[len(older_stack):]
    if (tuple(state.stack[:len(older_stack)]) != older_stack
            or len(additions) != len(pattern.outcome.pending) + 1):
        return False
    pending = tuple((item.source_object_id, item.semantic_key, tuple(item.targets)) for item in additions[:-1])
    returning = additions[-1]
    source = state.cards.get(returning.source_object_id)
    if (pending != pattern.outcome.pending or returning.kind != "triggered_ability"
            or returning.controller != pattern.proposer or source is None
            or source.zone != "graveyard" or source.ref not in activations[-1].choices["cost_cards"]
            or returning.targets or returning.context.get("trigger_target_selection_pending")):
        return False
    for _ in seats:
        state = session.state
        seat = state.priority_player
        if (seat not in seats or state.pending_decision is None
                or state.pending_decision.kind != "priority" or state.stack[-1] != returning):
            return False
        if at_window(seat, DEFERRED_RETURN_WINDOW):
            return True
        if len(state.priority_passes) + 1 >= len(seats):
            return False
        if not session.act(f"pilot:{seat}", {"action_id": "pass"}, priority_window_holds=preserve).ok:
            return False
    return False
