"""Advance the journal clocks of a proved interval between native priority windows."""

from collections.abc import Mapping
from dataclasses import dataclass

from .record_checkpoint import authoritative_state_hash


@dataclass(frozen=True, slots=True)
class PriorityInterval:
    refs: dict[str, int]
    events: int
    epochs: int
    revisions: int

    @classmethod
    def between(cls, before, after, *, stack_refs: int, trigger_batches: int,
                additional_refs: Mapping[str, int] | None = None):
        deltas = {key: count - before.ref_counters.get(key, 0) for key, count in after.ref_counters.items()}
        changed = {key for key, delta in deltas.items() if delta}
        allowed = {"S", "TB", "decision", "yield_change:stack", "yield_change:public"}
        expected_refs = additional_refs or {}
        if any(deltas.get(ref, 0) != expected for ref, expected in expected_refs.items()):
            return None
        allowed.update(expected_refs)
        events = after.event_sequence - before.event_sequence
        epochs = after.priority_epoch - before.priority_epoch
        revisions = after.revision - before.revision
        if (not before.ref_counters.keys() <= after.ref_counters.keys() or any(delta < 0 for delta in deltas.values())
                or changed - allowed
                or deltas.get("S") != stack_refs or deltas.get("TB", 0) != trigger_batches
                or deltas.get("decision", 0) <= 0 or min(events, epochs, revisions) <= 0):
            return None
        return cls(deltas, events, epochs, revisions)

    def reopen(self, engine, seat, repeats, holds, *, summary, details, changed_players,
               target_choice=False, private_draw=(), summary_code="life.shortcut", changed_objects=()) -> bool:
        state = engine.state
        state.ref_counters = {key: value + self.refs[key] * repeats for key, value in state.ref_counters.items()}
        state.ref_counters["decision"] -= 1
        state.priority_epoch += self.epochs * repeats - int(not target_choice)
        state.revision += self.revisions * repeats
        state.event_sequence += self.events * repeats - 1 - bool(private_draw)
        engine.permissions.invalidate_current()
        state.pending_decision = None
        if not target_choice:
            settled = authoritative_state_hash(state)
            if engine._stabilize() or authoritative_state_hash(state) != settled:
                return False
        engine._log(seat, summary_code, summary, details, changed_players=changed_players, changed_objects=changed_objects)
        if private_draw:
            cards = [state.cards[object_id] for object_id in private_draw]
            engine._log(seat, "card.draw.private", f"{seat} drew {len(cards)} cards in the approved repeats.",
                        {"objects": [card.ref for card in cards], "cards": [card.printed_name for card in cards]},
                        visibility=[seat, "analyst"], importance=0, changed_objects=list(private_draw),
                        changed_players=[seat])
        if target_choice:
            return engine._begin_pending_trigger_target_selection()
        priority = engine.turn_priority
        previous_holds = priority.window_holds
        priority.window_holds = holds
        try:
            priority.grant_stabilized_priority(seat)
            engine.pump()
        finally:
            priority.window_holds = previous_holds
        return state.priority_player == seat and state.pending_decision is not None and state.pending_decision.kind == "priority"
