"""Advance the journal clocks of a proved interval between native priority windows."""

from collections.abc import Mapping
from dataclasses import dataclass

from .record_checkpoint import authoritative_state_hash


_WINDOW_REFS = {"decision", "yield_change:stack", "yield_change:public"}


def advance_priority_clocks(state, repeats, *, epochs, revisions, issues_priority=True) -> None:
    state.priority_epoch += epochs * repeats - int(issues_priority)
    state.revision += revisions * repeats


def settle_projected_window(engine, *, target_choice=False) -> bool:
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    if target_choice:
        return True
    # An SBA can mutate the board and still leave no choice pending.
    settled = authoritative_state_hash(engine.state)
    return not engine._stabilize() and authoritative_state_hash(engine.state) == settled


def open_projected_priority(engine, seat, holds) -> None:
    priority = engine.turn_priority
    previous_holds = priority.window_holds
    priority.window_holds = holds
    try:
        priority.grant_stabilized_priority(seat)
        engine.pump()
    finally:
        priority.window_holds = previous_holds


def at_projected_priority(state, seat) -> bool:
    pending = state.pending_decision
    return state.priority_player == seat and pending is not None and pending.kind == "priority"


@dataclass(frozen=True, slots=True)
class PriorityInterval:
    refs: dict[str, int]
    events: int
    epochs: int
    revisions: int

    @classmethod
    def measure(cls, before, after):
        prior, current = before.ref_counters, after.ref_counters
        if not prior.keys() <= current.keys():
            return None
        deltas = {}
        for key, count in current.items():
            delta = count - prior.get(key, 0)
            if delta < 0:
                return None
            deltas[key] = delta
        return cls(
            deltas, after.event_sequence - before.event_sequence,
            after.priority_epoch - before.priority_epoch, after.revision - before.revision,
        )

    def changes_only(self, *family_refs) -> bool:
        return all(not delta or key in _WINDOW_REFS or key in family_refs for key, delta in self.refs.items())

    def has_reopening_steps(self) -> bool:
        return min(self.events, self.epochs, self.revisions, self.refs.get("decision", 0)) > 0

    @classmethod
    def between(cls, before, after, *, stack_refs: int, trigger_batches: int,
                additional_refs: Mapping[str, int] | None = None):
        interval = cls.measure(before, after)
        if interval is None or not interval.has_reopening_steps():
            return None
        expected_refs = additional_refs or {}
        if any(interval.refs.get(ref, 0) != expected for ref, expected in expected_refs.items()):
            return None
        if (not interval.changes_only("S", "TB", *expected_refs)
                or interval.refs.get("S") != stack_refs or interval.refs.get("TB", 0) != trigger_batches):
            return None
        return interval

    def advance(self, state, repeats, *, event_rows=1, target_choice=False) -> None:
        state.ref_counters = {key: value + self.refs[key] * repeats for key, value in state.ref_counters.items()}
        # The final live grant or target continuation issues the next decision.
        state.ref_counters["decision"] -= 1
        advance_priority_clocks(
            state, repeats, epochs=self.epochs, revisions=self.revisions, issues_priority=not target_choice,
        )
        if event_rows is not None:
            state.event_sequence += self.events * repeats - event_rows

    def reopen(self, engine, seat, repeats, holds, *, summary, details, changed_players,
               target_choice=False, private_draw=(), summary_code="life.shortcut", changed_objects=()) -> bool:
        state = engine.state
        self.advance(state, repeats, event_rows=1 + bool(private_draw), target_choice=target_choice)
        if not settle_projected_window(engine, target_choice=target_choice):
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
        open_projected_priority(engine, seat, holds)
        return at_projected_priority(state, seat)
