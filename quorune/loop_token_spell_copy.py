"""Verify a public spell-copy recurrence that creates one hasty token."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from .loop_transcript import public_effect_events, state_changed_outside
from .model import CardInstance, Event, GameState


TOKEN_SPELL_COPY_EVENTS = frozenset({
    "priority.pass", "stack.copy", "stack.resolve", "stack.trigger", "token.create",
    "trigger.delayed.created", "state.objects_ceased",
})


@dataclass(frozen=True, slots=True)
class TokenSpellCopy:
    original: str
    specimen: str | None
    trigger_program: str
    token_name: str


def token_spell_copy_boundary(state: GameState, seat: str) -> bool:
    pending = state.pending_decision
    if (state.priority_player is not None or state.priority_passes or pending is None
            or pending.kind != "semantic.target" or tuple(pending.actors) != (seat,) or len(state.stack) != 2):
        return False
    original, trigger = state.stack
    return (original.kind == "spell" and original.controller == seat and trigger.kind == "triggered_ability"
            and trigger.controller == seat and not trigger.targets
            and trigger.context.get("trigger_target_selection_pending") is True
            and pending.payload_by_actor.get(seat, {}).get("stack") == trigger.ref)


def token_spell_copy_specimen(state: GameState, outcome: TokenSpellCopy) -> CardInstance | None:
    if outcome.specimen is None:
        return state.cards.get(state.stack[-1].source_object_id) if len(state.stack) == 2 else None
    return next((card for card in state.cards.values() if card.ref == outcome.specimen), None)


def token_spell_copy_retarget_open(state: GameState, seat: str, outcome: TokenSpellCopy) -> bool:
    pending = state.pending_decision
    if pending is None or pending.kind != "semantic.choice" or tuple(pending.actors) != (seat,):
        return False
    payload = pending.payload_by_actor.get(seat, {})
    return payload.get("operation") == "copy_stack_item" and payload.get("target_stack") == outcome.original


def _copy_effects(events: Sequence[Event]) -> list[Event]:
    return [event for event in events if event.code not in {"decision.response", "priority.pass"}]


def public_token_spell_copy(events: Sequence[Event], seat: str, original: str, specimen: str,
                            old_trigger: str, next_trigger: str) -> tuple[str, str] | None:
    public = public_effect_events(events, TOKEN_SPELL_COPY_EVENTS, omit_passes=True)
    if public is None:
        return None
    if (tuple(event.code for event in public) != (
        "stack.copy", "stack.resolve", "token.create", "trigger.delayed.created",
        "stack.resolve", "state.objects_ceased", "stack.trigger",
    ) or any(event.actor != seat for event in (*public[:5], public[6]))):
        return None
    copy, resolved, created, cleanup, copied, ceased, trigger = (event.details for event in public)
    token, program = trigger.get("source"), trigger.get("semantic_program")
    if (not all(isinstance(ref, str) and ref for ref in (token, program, copy.get("copy_stack")))
            or copy.get("source_stack") != original or copy.get("targets") != [specimen]
            or resolved.get("stack") != old_trigger or resolved.get("effects") != []
            or created.get("objects") != [token] or created.get("base_quantity") != 1 or created.get("replacement_count") != 0
            or cleanup.get("condition") != {"phase": "ending", "step": "end_step"}
            or copied.get("stack") != copy.get("copy_stack") or copied.get("destination") != "graveyard"
            or copied.get("effects") != [{"op": "create_token_batch", "controller": "$controller",
                                          "copy_batch": {"schema_version": 3, "kind": "announced_hasty_copies"}}]
            or not isinstance(ceased.get("objects"), list) or len(ceased["objects"]) != 1
            or not isinstance(ceased["objects"][0], dict)
            or ceased["objects"][0].get("kind") != "spell_copy" or ceased["objects"][0].get("zone") != "graveyard"
            or trigger.get("stack") != next_trigger or trigger.get("event") != "permanent.enter"):
        return None
    return token, program


def token_spell_copy_pass_bounds(events: Sequence[Event], first_selection: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
    _, copied, created, _, _, _, _ = _copy_effects(events)
    return (first_selection, copied.event_id), (copied.event_id, created.event_id)


def verify_token_spell_copy(before: GameState, after: GameState, seat: str, outcome: TokenSpellCopy,
                           journal_fields: set[str]) -> bool:
    if (not token_spell_copy_boundary(before, seat) or not token_spell_copy_boundary(after, seat)
            or before.stack[0] != after.stack[0] or before.stack[0].ref != outcome.original
            or before.stack[-1].semantic_key != outcome.trigger_program
            or after.stack[-1].semantic_key != outcome.trigger_program
            or after.timestamp_sequence != before.timestamp_sequence + 3
            or before.players.keys() != after.players.keys() or not before.cards.keys() <= after.cards.keys()
            or state_changed_outside(before, after, journal_fields | {
                "players", "cards", "stack", "delayed_triggers", "turn_history", "timestamp_sequence",
                })):
        return False
    events = after.events[len(before.events):]
    new_trigger = after.stack[-1]
    specimen = token_spell_copy_specimen(before, outcome)
    if (specimen is None or specimen.zone != "battlefield" or specimen.controller != seat
            or specimen.face_down or specimen.phased_out or specimen.printed_name != outcome.token_name):
        return False
    receipt = public_token_spell_copy(events, seat, outcome.original, specimen.ref, before.stack[-1].ref, new_trigger.ref)
    token = after.cards.get(new_trigger.source_object_id)
    if (token is None or not token.is_token or token.zone != "battlefield" or token.owner != seat or token.controller != seat
            or token.face_down or token.phased_out or token.printed_name != outcome.token_name
            or token.annotations.get("copied_from") != specimen.object_id
            or receipt != (token.ref, outcome.trigger_program)):
        return False
    added = after.cards.keys() - before.cards.keys()
    if (len(added) != 2 or token.object_id not in added
            or any(card != after.cards[key] for key, card in before.cards.items())):
        return False
    copy_id, = added - {token.object_id}
    copy = after.cards[copy_id]
    if (not copy.is_spell_copy or copy.zone != "outside"
            or copy.annotations.get("copied_from") != before.stack[0].card_object_id
            or copy.ref != _copy_effects(events)[5].details["objects"][0]["object"]):
        return False
    for actor, player in before.players.items():
        latest = after.players[actor]
        zones = {**player.zones, "battlefield": [*player.zones["battlefield"], token.object_id]} if actor == seat else player.zones
        stats = {key: value for key, value in player.stats.items() if key != "decision_optimization"}
        if actor == seat:
            turn = str(before.turn_sequence)
            counts = stats.get("tokens_created_by_turn", {})
            stats["tokens_created_by_turn"] = {**counts, turn: counts.get(turn, 0) + 1}
        if (replace(latest, stats=player.stats) != replace(player, zones=zones)
                or stats != {key: value for key, value in latest.stats.items() if key != "decision_optimization"}):
            return False
    delayed = after.delayed_triggers
    if len(delayed) != len(before.delayed_triggers) + 1 or delayed[:-1] != before.delayed_triggers:
        return False
    cleanup = delayed[-1]
    if (cleanup.source_object_id != copy.object_id or cleanup.controller != seat or not cleanup.once or not cleanup.active
            or cleanup.created_turn_sequence != before.turn_sequence or cleanup.event_kind != "step.begin"
            or cleanup.referred_object_ids != [token.object_id]
            or cleanup.condition != {"phase": "ending", "step": "end_step"}):
        return False
    movement = cleanup.stack_template.get("context", {}).get("dynamic_effects")
    if movement != [{"op": "move_if_in_zone", "cards": [{"card": token.ref, "expected_zone_change_counter": token.zone_change_counter,
                                                         "expected_object_identity": token.logical_object_id}],
                     "from": "battlefield", "destination": "exile"}]:
        return False
    old, new = before.turn_history, after.turn_history
    if old is None or new is None or new.events[:-1] != old.events:
        return False
    fact = new.events[-1]
    return (fact.kind == "permanent_entered" and fact.actor == seat and fact.token
            and fact.object_incarnation == token.logical_object_id)
