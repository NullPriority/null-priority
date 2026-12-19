import itertools
import unittest
from types import SimpleNamespace

from quorune.errors import GameRuleError
from quorune.rules.reflexive_triggers import ReflexiveOccurrences, enqueue_reflexive_occurrences
from quorune.trigger_batches import PendingTriggerBatch


class ReflexiveOccurrenceTests(unittest.TestCase):
    def setUp(self):
        serial = itertools.count(1)
        seats = ("A", "B", "C")
        self.host = SimpleNamespace(
            seats=seats, active_seats=seats, semantics={},
            state=SimpleNamespace(cards={}, pending_trigger_batches=[], turn_sequence=1, priority_epoch=1),
            apnap_order=lambda: seats, _next_ref=lambda prefix: f"{prefix}{next(serial)}",
            _stable_runtime_id=lambda kind, ref: f"{kind}-{ref}",
        )
        self.parent = SimpleNamespace(
            controller="B", ref="S0", label="Original", source_object_id="source", card_object_id=None,
            context={"source_logical_object_id": "old", "private_choice": "hidden-card"},
        )
        self.child = SimpleNamespace(
            target_schema=None, to_dict=lambda: {"effects": [{"op": "gain_life", "amount": 1}]},
        )

    def submit(self, history):
        return enqueue_reflexive_occurrences(
            self.host, self.parent, self.child, history, source_id="source", source_context={},
        )

    def test_distinct_events_retain_original_controller_and_source(self):
        refs = self.submit(ReflexiveOccurrences("S0", ("private-e1", "private-e1", "private-e2")))
        self.assertEqual(("S1", "S2"), refs)
        self.parent.controller = "C"
        batch, = self.host.state.pending_trigger_batches
        saved = batch.to_dict()
        self.assertNotIn("private-e", repr(saved))
        self.assertNotIn("hidden-card", repr(saved))
        restored = PendingTriggerBatch.from_dict(saved)
        self.assertEqual(saved, restored.to_dict())
        group, = restored.groups
        self.assertEqual("B", group.controller)
        self.assertEqual(refs, tuple(item.ref for item in group.items))
        for item in group.items:
            payload = item.to_dict()
            self.assertEqual("source", payload["source_object_id"])
            self.assertEqual("old", payload["context"]["source_logical_object_id"])
            self.assertEqual("S0", payload["context"]["reflexive_parent"])

    def test_elective_cost_aggregates_only_inside_one_resolution(self):
        for ref in ("S0", "S9"):
            self.parent.ref = ref
            self.assertEqual((), self.submit(ReflexiveOccurrences(ref, (), repeated_payment=True)))
            refs = self.submit(ReflexiveOccurrences(ref, ("first", "second"), repeated_payment=True))
            self.assertEqual(1, len(refs))
        batch, = self.host.state.pending_trigger_batches
        group, = batch.groups
        self.assertEqual(["S0", "S9"], [i.to_dict()["context"]["reflexive_parent"] for i in group.items])

    def test_invalid_history_cannot_partially_queue_or_spend_refs(self):
        for history in (
            ReflexiveOccurrences("S9", ("one",)),
            ReflexiveOccurrences("S0", ("one", "")),
            ReflexiveOccurrences("S0", ("one",), repeated_payment=1),
        ):
            with self.assertRaises(GameRuleError):
                self.submit(history)
        self.assertEqual([], self.host.state.pending_trigger_batches)
        self.assertEqual(("S1",), self.submit(ReflexiveOccurrences("S0", ("valid",))))
