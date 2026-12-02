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
    for object_id, card in before.cards.items():
        current = after.cards[object_id]
        if current == card:
            continue
        if (card.zone != "battlefield" or card.controller != proposer or card.owner != proposer
                or card.face_down or card.phased_out or card.is_token or card.attached_to or card.attachments
                or current.zone_change_counter != card.zone_change_counter + 2
                or replace(current, zone_change_counter=card.zone_change_counter, zone_timestamp=card.zone_timestamp,
                           acquired_control_timestamp=card.acquired_control_timestamp,
                           acquired_control_turn_count=card.acquired_control_turn_count,
                           entered_battlefield_turn_sequence=card.entered_battlefield_turn_sequence,
                           has_left_battlefield=card.has_left_battlefield) != card):
            return None
        returned.add(object_id)
    if (not returned or not queued_sources <= returned
            or after.timestamp_sequence != before.timestamp_sequence + 2 * len(returned)):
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


def deferred_damage_steps(steps):
    return tuple(
        (step.offer.get("source"), str(step.offer.get("label") or "Activate the demonstrated ability."), None)
        for step in steps if step.offer.get("action") == "activate"
    ) + (("", "Leave the newly queued abilities on the stack. Their choices remain open.", None),)
