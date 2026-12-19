"""Verify a public return to the same battlefield and paired resources."""

from collections.abc import Mapping
from dataclasses import fields, replace

from .loop_entry_ping import EntryPing, OpposingEntryGain, observed_entry_ping, observed_opposing_entry_gain
from .loop_transcript import public_effect_events, state_changed_outside
from .model import GameState, StackItem
from .untargeted_untap_model import UNTARGETED_UNTAP_OPERATION

BLINK_CYCLE_EVENTS = frozenset({
    "mana.ability", "mana.remaining", "stack.activate", "priority.pass", "creature.unpaired", "stack.resolve",
    "stack.trigger", "permanent.untap", "permanent.untap.choice", "creature.paired", "zone.move",
})


def blink_cycle_events(ping, opposing_gain):
    return (BLINK_CYCLE_EVENTS | ({"effect.damage"} if ping else set())
            | ({"effect.life"} if opposing_gain else set()))


def untap_return_trigger_boundary(state: GameState, seat: str) -> tuple[StackItem, tuple[str, ...]] | None:
    """Recognize a land-untap choice that leaves an existing public trigger on top."""
    decision = state.pending_decision
    if decision is None or decision.kind != "semantic.choice" or decision.actors != [seat] or len(state.stack) < 2:
        return None
    context = decision.payload_by_actor.get(seat, {})
    continuation = decision.continuation
    effect = continuation.get("effect")
    current, following = state.stack[-1], state.stack[-2]
    if (context.get("operation") != UNTARGETED_UNTAP_OPERATION or context.get("stack") != current.ref
            or continuation.get("stack_ref") != current.ref or continuation.get("remaining")
            or not isinstance(effect, Mapping) or effect.get("op") != UNTARGETED_UNTAP_OPERATION
            or current.kind != "triggered_ability" or current.controller != seat
            or following.kind != "triggered_ability" or following.controller != seat
            or following.targets or following.modes or following.context.get("trigger_target_selection_pending")
            or not following.source_object_id or not following.semantic_key):
        return None
    source = state.cards.get(following.source_object_id)
    if source is None or source.zone != "battlefield" or source.face_down or source.phased_out:
        return None
    return following, tuple(item.ref for item in state.stack[:-2])


def public_blink_cycle_outcome(
    before: GameState, after: GameState, seat: str, object_id: str, journal_fields: set[str],
    ping: EntryPing | None = None,
    opposing_gain: OpposingEntryGain | None = None,
) -> tuple[str, tuple[str, ...]] | None:
    old = before.cards.get(object_id)
    new = after.cards.get(object_id)
    if (old is None or new is None or old.zone != "battlefield" or old.owner != seat or old.controller != seat
            or old.face_down or old.phased_out or old.is_token or old.attachments or old.attached_to is not None
            or new.zone_change_counter != old.zone_change_counter + 2
            or after.timestamp_sequence != before.timestamp_sequence + 2
            or new.zone_timestamp != after.timestamp_sequence or new.acquired_control_timestamp != new.zone_timestamp
            or replace(new, zone_change_counter=old.zone_change_counter, zone_timestamp=old.zone_timestamp,
                       acquired_control_timestamp=old.acquired_control_timestamp) != old):
        return None
    if before.cards.keys() != after.cards.keys() or any(
        card != after.cards[key] for key, card in before.cards.items() if key != object_id
    ):
        return None
    if state_changed_outside(before, after, journal_fields | {"players", "cards", "soulbond_pairs", "turn_history", "timestamp_sequence"}) or before.stack or after.stack:
        return None
    preceding_pairs = tuple(pair for pair in before.soulbond_pairs
                            if any(member.identity.object_id == object_id for member in (pair.first, pair.second)))
    returned_pairs = tuple(pair for pair in after.soulbond_pairs
                           if any(member.identity.object_id == object_id for member in (pair.first, pair.second)))
    if len(preceding_pairs) != 1 or len(returned_pairs) != 1:
        return None
    previous, returned = preceding_pairs[0], returned_pairs[0]
    def normalize(member):
        if member.identity.object_id != object_id:
            return member
        if member.identity.logical_object_id != new.logical_object_id:
            return None
        return replace(member, identity=replace(member.identity, logical_object_id=old.logical_object_id))

    first, second = normalize(returned.first), normalize(returned.second)
    if (first is None or second is None or previous.controller != seat
            or replace(returned, pair_id=previous.pair_id, first=first, second=second) != previous
            or tuple(pair for pair in before.soulbond_pairs if pair != previous)
            != tuple(pair for pair in after.soulbond_pairs if pair != returned)):
        return None
    partner = next(member.identity.object_id for member in (previous.first, previous.second)
                   if member.identity.object_id != object_id)
    partner_card = before.cards.get(partner)
    if (partner_card is None or partner_card.controller != seat or partner_card.zone != "battlefield"
            or partner_card.face_down or partner_card.phased_out):
        return None

    public = public_effect_events(after.events[len(before.events):], blink_cycle_events(ping, opposing_gain))
    if public is None:
        return None
    if ping is not None and observed_entry_ping(before, after, seat, life_gain=opposing_gain) != ping:
        return None
    if opposing_gain is not None and observed_opposing_entry_gain(before, after, seat) != opposing_gain:
        return None
    resolutions = [event.details for event in public if event.code == "stack.resolve"]
    activations = [event for event in public if event.code == "stack.activate"]
    if (len(resolutions) != 3 + (ping is not None) + (opposing_gain is not None)
            or len(activations) != 1 or activations[0].actor != seat
            or activations[0].details.get("source") != old.ref
            or resolutions[0].get("stack") != activations[0].details.get("stack")
            or sum(row.get("effects") == [] for row in resolutions[1:]) != 2):
        return None
    effects = resolutions[0].get("effects") or ()
    if (len(effects) != 2 or any(effect.get("op") != "linked_exile_return" for effect in effects)
            or effects[0].get("phase") != "exile" or effects[1].get("phase") != "return"
            or effects[0].get("cards") != "$source.zone_object"
            or not effects[0].get("binding_id") or effects[0]["binding_id"] != effects[1].get("binding_id")
            or any(effect.get("spec") != {
                "schema_version": 1, "timing": "immediate", "controller": "actor",
                "tapped": False, "entry_counters": [], "keywords": [],
            } for effect in effects)):
        return None
    untaps = tuple(event.details.get("object") for event in public if event.code == "permanent.untap")
    if not untaps or any(type(ref) is not str for ref in untaps) or len(set(untaps)) != len(untaps):
        return None
    if (sum(event.code == "creature.paired" for event in public) != 1
            or sum(event.code == "creature.unpaired" for event in public) != 1):
        return None
    moves = [(event.details.get("object"), event.details.get("from"), event.details.get("to"))
             for event in public if event.code == "zone.move"]
    if moves and moves != [(old.ref, "battlefield", "exile"), (old.ref, "exile", "battlefield")]:
        return None
    old_history, new_history = before.turn_history, after.turn_history
    if (old_history is None or new_history is None or old_history.turn_sequence != new_history.turn_sequence
            or new_history.events[:len(old_history.events)] != old_history.events):
        return None
    added = new_history.events[len(old_history.events):]
    facts = tuple((fact.kind, fact.actor, fact.object_incarnation) for fact in added[:3])
    if facts != (
        ("card_arrived_exile", seat, f"{object_id}@{old.zone_change_counter + 1}"),
        ("permanent_left", seat, old.logical_object_id),
        ("permanent_entered", seat, new.logical_object_id),
    ):
        return None
    remaining = added[3:]
    if opposing_gain is not None:
        if not remaining or not opposing_gain.matches_fact(remaining[0]):
            return None
        remaining = remaining[1:]
    if ping is not None:
        source = next(card for card in before.cards.values() if card.ref == ping.source)
        if not ping.matches_facts(remaining, seat, source.logical_object_id):
            return None
    elif remaining:
        return None
    return partner_card.ref, untaps
