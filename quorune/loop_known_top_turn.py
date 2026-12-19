"""Recognize repeatable extra turns whose turn-based draw is publicly determined."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from .loop_transcript import public_effect_events, state_changed_outside
from .model import Event, GameState


_TURN_TRANSITIONS = frozenset({"priority.pass", "mana.produce", "step.begin", "combat.end", "turn.cleanup", "permanent.untap"})
_NONPUBLIC_RECEIPTS = frozenset({"decision.response", "card.draw.private"})
_PUBLIC_SEQUENCE = (
    "mana.ability", "stack.cast", "turn.extra.scheduled", "stack.resolve", "stack.cast", "stack.resolve",
    "stack.trigger", "stack.trigger", "card.return_from_graveyard_to_owner_hand", "stack.resolve",
    "zone.move", "stack.resolve", "turn.begin", "card.draw",
)


KNOWN_TOP_TURN_EVENTS = frozenset(_PUBLIC_SEQUENCE) | _TURN_TRANSITIONS


@dataclass(frozen=True, slots=True)
class KnownTopTurn:
    mana_source: str
    mana_ability: str
    turn_spell: str
    return_spell: str
    blink_targets: tuple[str, str]
    hand_trigger: tuple[str, str]
    library_trigger: tuple[str, str]
    turn_targets: tuple[str, ...]


def schedules_turn_for_caster(effects, seat, targets) -> bool:
    if targets not in ((), (seat,)):
        return False
    player = "$target.0" if targets else "$controller"
    return effects == [{"op": "extra_turn", "player": player, "source": "$source"}]


def public_known_top_turn(events: Sequence[Event], seat: str) -> KnownTopTurn | None:
    """Bind the known draw from public actions and counts, without reading a private draw row."""
    public = public_effect_events(events, KNOWN_TOP_TURN_EVENTS, private_bookkeeping=_NONPUBLIC_RECEIPTS)
    if public is None:
        return None
    moves = [event for event in public if event.code not in _TURN_TRANSITIONS]
    blink_moves: list[Event] = []
    if len(moves) == len(_PUBLIC_SEQUENCE) + 4 and tuple(event.code for event in moves[5:9]) == ("zone.move",) * 4:
        blink_moves = moves[5:9]
        moves = [*moves[:5], *moves[9:]]
    if tuple(event.code for event in moves) != _PUBLIC_SEQUENCE:
        return None
    mana, cast_turn, scheduled, resolved_turn, cast_return, resolved_return, first, second, move_hand, resolved_hand, top, resolved_top, began, drawn = moves
    now = cast_turn.turn_sequence
    if (any(event.turn_sequence != now or event.active_player != seat for event in moves[:-2])
            or any(event.turn_sequence != now + 1 or event.active_player != seat for event in (began, drawn))
            or any(event.actor != seat for event in moves if event is not top)
            or drawn.step != "draw" or drawn.phase != "beginning"):
        return None
    if len([event for event in public if event.code == "turn.cleanup"]) != 1 or any(
        event.details.get("attackers") != 0 or event.details.get("blockers") != 0
        for event in public if event.code == "combat.end"
    ):
        return None
    steps = [(event.phase, event.step) for event in public if event.code == "step.begin" and event.turn_sequence == now + 1]
    if steps != [("beginning", "untap"), ("beginning", "upkeep"), ("beginning", "draw"), ("precombat_main", "main")]:
        return None
    mana_source, mana_ability = mana.details.get("source"), mana.details.get("ability")
    turn_spell, return_spell = cast_turn.details.get("object"), cast_return.details.get("object")
    targets = cast_return.details.get("targets")
    turn_targets = cast_turn.details.get("targets")
    if (not all(isinstance(part, str) and part for part in (mana_source, mana_ability, turn_spell, return_spell))
            or turn_spell == return_spell or mana.details.get("from") != "battlefield" or mana.details.get("cost_objects")
            or cast_turn.details.get("from") != "hand" or turn_targets not in ([], [seat])
            or cast_return.details.get("from") != "hand" or not isinstance(targets, list) or len(targets) != 2
            or any(not isinstance(ref, str) or not ref for ref in targets)
            or targets[0] == targets[1] or mana_source not in targets):
        return None
    if blink_moves:
        expected_blink = {
            (ref, "battlefield", "exile") for ref in targets
        } | {
            (ref, "exile", "battlefield") for ref in targets
        }
        if ({(e.details.get("object"), e.details.get("from"), e.details.get("to")) for e in blink_moves} != expected_blink
                or any(e.turn_sequence != now or e.active_player != seat for e in blink_moves)
                or any(e.actor not in (seat, None) for e in blink_moves)):
            return None
    if (scheduled.details.get("source") != turn_spell or began.details.get("source") != turn_spell
            or not isinstance(scheduled.details.get("turn"), str)
            or began.details.get("turn_id") != scheduled.details["turn"] or began.details.get("extra") is not True
            or resolved_turn.details.get("stack") != cast_turn.details.get("stack")
            or not schedules_turn_for_caster(resolved_turn.details.get("effects"), seat, tuple(turn_targets))
            or resolved_return.details.get("stack") != cast_return.details.get("stack")
            or not _returns_blinked_targets(resolved_return.details.get("effects"))):
        return None
    if (move_hand.details.get("object") != return_spell or move_hand.details.get("origin") != "graveyard"
            or move_hand.details.get("destination") != "hand" or move_hand.details.get("owner") != seat
            or resolved_hand.details.get("effects") != [{"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"}]
            or (top.details.get("object"), top.details.get("from"), top.details.get("to")) != (turn_spell, "graveyard", "library")
            or resolved_top.details.get("effects") != [{"op": "move", "card": turn_spell, "destination": "library", "position": "top"}]
            or drawn.details != {"count": 1, "reason": "turn-based draw"}):
        return None
    trigger_refs = (first.details.get("stack"), second.details.get("stack"))
    if any(not isinstance(ref, str) or not ref for ref in trigger_refs) or trigger_refs[0] == trigger_refs[1]:
        return None
    triggers = dict(zip(trigger_refs, (first, second), strict=True))
    hand = triggers.get(resolved_hand.details.get("stack"))
    library = triggers.get(resolved_top.details.get("stack"))
    if (hand is None or library is None or hand is library
            or any(row.details.get("event") != "permanent.enter" for row in (hand, library))):
        return None
    hand_identity = hand.details.get("source"), hand.details.get("semantic_program")
    library_identity = library.details.get("source"), library.details.get("semantic_program")
    if ({hand_identity[0], library_identity[0]} != set(targets)
            or not all(isinstance(part, str) and part for part in (*hand_identity, *library_identity))):
        return None
    return KnownTopTurn(
        mana_source, mana_ability, turn_spell, return_spell, tuple(targets), hand_identity, library_identity,
        tuple(turn_targets),
    )


def _returns_blinked_targets(effects) -> bool:
    if not isinstance(effects, list) or len(effects) != 2:
        return False
    exile, returned = effects
    if not isinstance(exile, dict) or not isinstance(returned, dict):
        return False
    spec = {"schema_version": 1, "timing": "immediate", "controller": "actor", "tapped": False,
            "entry_counters": [], "keywords": []}
    return (isinstance(exile.get("binding_id"), str) and bool(exile["binding_id"])
            and exile == {"op": "linked_exile_return", "phase": "exile", "binding_id": exile["binding_id"],
                          "cards": "$targets", "spec": spec}
            and returned == {"op": "linked_exile_return", "phase": "return", "binding_id": exile["binding_id"], "spec": spec})


def witnessed_known_top_turn(state: GameState, seat: str) -> KnownTopTurn | None:
    """Require two matching native demonstrations and their same main-phase boundary."""
    pending = state.pending_decision
    if (state.active_player != seat or state.priority_player != seat or state.stack or state.extra_turns
            or state.priority_passes or (state.phase, state.step) != ("precombat_main", "main")
            or pending is None or pending.kind != "priority" or tuple(pending.actors) != (seat,)):
        return None
    events = state.events[-256:]
    starts = [i for i, event in enumerate(events) if event.code == "mana.ability"]
    if len(starts) < 2:
        return None
    first, last = starts[-2:]
    if (events[first].turn_sequence, events[last].turn_sequence) != (state.turn_sequence - 2, state.turn_sequence - 1):
        return None
    observed = public_known_top_turn(events[last:], seat)
    if (observed is None or public_known_top_turn(events[first:last], seat) != observed
            or not state.current_turn.extra or state.current_turn.source != observed.turn_spell):
        return None
    refs = {observed.turn_spell, observed.return_spell, *observed.blink_targets}
    cards = {card.ref: card for card in state.cards.values() if card.ref in refs
             and card.controller == seat and not card.face_down and not card.phased_out}
    for ref in (observed.turn_spell, observed.return_spell):
        if ref not in cards or cards[ref].zone != "hand" or cards[ref].owner != seat:
            return None
    for ref in observed.blink_targets:
        if ref not in cards or cards[ref].zone != "battlefield" or cards[ref].tapped:
            return None
    return observed


def known_top_turn_draw_ready(state: GameState, events: Sequence[Event], seat: str, outcome: KnownTopTurn) -> bool:
    """Check the actual top only after the authorized return has happened."""
    placed = any(event.code == "zone.move" and (
        event.details.get("object"), event.details.get("from"), event.details.get("to")
    ) == (outcome.turn_spell, "graveyard", "library") for event in events)
    if any(event.code == "card.draw" for event in events):
        return True
    if not placed:
        return state.phase != "beginning" or state.step not in {"upkeep", "draw"}
    library = state.players[seat].zones["library"]
    return bool(library and state.cards[library[-1]].ref == outcome.turn_spell)


def verify_known_top_turn(before: GameState, after: GameState, seat: str, outcome: KnownTopTurn,
                          journal_fields: set[str]) -> bool:
    events = after.events[len(before.events):]
    if (public_known_top_turn(events, seat) != outcome
            or after.turn_sequence != before.turn_sequence + 1 or after.active_player != seat
            or before.stack or after.stack or before.extra_turns or after.extra_turns
            or not after.current_turn.extra or after.current_turn.source != outcome.turn_spell
            or before.players.keys() != after.players.keys() or before.cards.keys() != after.cards.keys()
            or state_changed_outside(before, after, journal_fields | {
                "players", "cards", "current_turn", "turn_sequence", "turn_history",
                "spell_resolution_name_ledger", "timestamp_sequence",
                })):
        return False
    # This command has already been approved and has executed. Verify that the
    # native draw actually moved the publicly announced physical card.
    draws = [event for event in events if event.code == "card.draw.private"]
    if len(draws) != 1 or draws[0].actor != seat or draws[0].details.get("objects") != [outcome.turn_spell]:
        return False
    spell = next((card for card in after.cards.values() if card.ref == outcome.turn_spell), None)
    if spell is None or spell.zone != "hand" or spell.owner != seat or spell.face_down:
        return False
    affected = {outcome.turn_spell, outcome.return_spell, *outcome.blink_targets}
    for key, new in after.cards.items():
        if new.ref in affected:
            continue
        old = before.cards[key]
        if new == old:
            continue
        old_mark = old.annotations.get("last_permanent_activation")
        new_mark = new.annotations.get("last_permanent_activation")
        if (old.zone != "battlefield" or new.zone != "battlefield"
                or new_mark != [old.logical_object_id, before.turn_sequence]
                or (old_mark is not None and (
                    not isinstance(old_mark, list) or len(old_mark) != 2
                    or old_mark[0] != old.logical_object_id
                    or type(old_mark[1]) is not int or old_mark[1] >= before.turn_sequence
                ))):
            return False
        restored = {k: v for k, v in new.annotations.items() if k != "last_permanent_activation"}
        if old_mark is not None:
            restored["last_permanent_activation"] = old_mark
        if replace(new, annotations=restored) != old:
            return False
    for actor, player in before.players.items():
        latest = after.players[actor]
        if actor == seat:
            if (latest.turns_begun != player.turns_begun + 1 or latest.draw_history[:-1] != player.draw_history
                    or len(latest.draw_history) != len(player.draw_history) + 1
                    or latest.draw_history[-1].get("object") != outcome.turn_spell
                    or latest.draw_history[-1].get("turn_sequence") != after.turn_sequence):
                return False
            if replace(latest, stats=player.stats, draw_history=player.draw_history,
                       turns_begun=player.turns_begun, last_upkeep_timestamp=player.last_upkeep_timestamp) != player:
                return False
            stats = {key: value for key, value in player.stats.items() if key != "decision_optimization"}
            for field in ("cards_drawn_by_turn", "cards_drawn_in_draw_step_by_turn"):
                stats[field] = {**stats.get(field, {}), str(after.turn_sequence): 1}
        else:
            if replace(latest, stats=player.stats) != player:
                return False
            stats = {key: value for key, value in player.stats.items() if key != "decision_optimization"}
        if stats != {key: value for key, value in latest.stats.items() if key != "decision_optimization"}:
            return False
    history = after.turn_history
    return (history is not None and history.turn_sequence == after.turn_sequence
            and history.previous_turn_sequence == before.turn_sequence and history.previous_active_player == seat
            and history.previous_spell_cast_counts == {seat: 2}
            and len(history.events) == 1 and history.events[0].kind == "card_drawn"
            and history.events[0].actor == seat and history.events[0].object_incarnation == spell.logical_object_id)


def known_top_turn_steps(result, steps, phase_windows):
    return ((result.mana_source, "Produce the demonstrated mana.", None),
            (result.turn_spell, "Resolve the spell to schedule the extra turn.", "before-turn-spell"),
            (result.return_spell, "Resolve the spell to return the two permanents.", "before-return-spell"),
            (result.hand_trigger[0], "Return the blink spell to hand.", "before-hand-return"),
            (result.library_trigger[0], "Put the extra-turn spell on top of the library.", "before-top-return"),
            (result.turn_spell, "Extra-turn upkeep, before drawing the known card.", "before-known-draw"),
            *(("", label, window) for clock, (window, label) in phase_windows.items()
              if any(step.action_id == "pass" and step.turn_clock == clock for step in steps)))
