import itertools
import unittest
from copy import copy
from types import SimpleNamespace

from quorune.errors import GameRuleError
from quorune.rules.reflexive_triggers import (
    ReflexiveOccurrences,
    enqueue_captured_reflexive_trigger,
    enqueue_resolving_reflexive,
)
from quorune.trigger_batches import PendingTriggerBatch


class ReflexiveDispatchTests(unittest.TestCase):
    """CR 603.12a at the internal post-commit boundary, before APNAP placement."""

    def setUp(self):
        self.parent = SimpleNamespace(
            controller="B", ref="S0", kind="triggered_ability", label="Original",
            source_object_id="source", context={
                "source_logical_object_id": "old", "currently_resolving": True,
                "private_choice": "hidden-card",
            },
        )
        seats = tuple("ABCD")
        serial = {}

        def next_ref(prefix):
            serial[prefix] = serial.get(prefix, 0) + 1
            return f"{prefix}{serial[prefix]}"

        self.host = SimpleNamespace(
            semantics={}, seats=seats, active_seats=seats, apnap_order=lambda: seats,
            state=SimpleNamespace(
                stack=[self.parent], pending_trigger_batches=[], turn_sequence=1, priority_epoch=1,
                cards={"source": SimpleNamespace(logical_object_id="new", controller="C")},
            ),
            _next_ref=next_ref,
            _stable_runtime_id=lambda kind, ref: f"{kind}-{ref}",
        )
        self.child = SimpleNamespace(
            target_schema=None, effects=({'op': 'gain_life', 'amount': 1},),
            to_dict=lambda: {"effects": [{"op": "gain_life", "amount": 1}]},
        )

    def test_resolving_multiplicity_and_pending_roundtrip(self):
        for elective, expected in ((False, ("S1", "S2")), (True, ("S3",))):
            with self.subTest(elective=elective):
                self.parent.ref = "S8" if elective else "S0"
                for ids, refs in (((), ()), (("hidden-a", "hidden-a", "hidden-b"), expected)):
                    history = ReflexiveOccurrences(self.parent.ref, ids, repeated_payment=elective)
                    self.assertEqual(refs, enqueue_resolving_reflexive(
                        self.host, self.parent, self.child, occurrences=history,
                    ))
        self.parent.controller = "D"
        batch, = self.host.state.pending_trigger_batches
        saved = batch.to_dict()
        self.assertNotIn("hidden-", repr(saved))
        restored = PendingTriggerBatch.from_dict(saved)
        self.assertEqual(saved, restored.to_dict())
        group, = restored.groups
        items = [item.to_dict() for item in group.items]
        self.assertEqual(["S0", "S0", "S8"], [i["context"]["reflexive_parent"] for i in items])
        for item in items:
            self.assertEqual("B", item["controller"])
            self.assertEqual("source", item["source_object_id"])
            self.assertEqual("old", item["context"]["source_logical_object_id"])

    def test_stale_and_detached_frames_do_not_consume_refs(self):
        history = ReflexiveOccurrences("S0", ("event",))
        detached = copy(self.parent)
        with self.assertRaises(GameRuleError):
            enqueue_resolving_reflexive(self.host, detached, self.child, occurrences=history)
        self.parent.context["currently_resolving"] = False
        with self.assertRaises(GameRuleError):
            enqueue_resolving_reflexive(self.host, self.parent, self.child, occurrences=history)
        self.parent.context["currently_resolving"] = True
        with self.assertRaises(GameRuleError):
            enqueue_resolving_reflexive(
                self.host, self.parent, self.child, occurrences=ReflexiveOccurrences("S8", ("event",)),
            )
        self.assertEqual([], self.host.state.pending_trigger_batches)
        self.assertEqual("S1", enqueue_resolving_reflexive(self.host, self.parent, self.child))

    def test_captured_event_has_no_payment_authority(self):
        self.host.state.stack.clear()
        self.parent.context.pop("currently_resolving")
        with self.assertRaises(GameRuleError):
            enqueue_captured_reflexive_trigger(
                self.host, self.parent, self.child, source_id="source",
                occurrences=ReflexiveOccurrences("S0", ("a", "b"), repeated_payment=True),
            )
        self.assertEqual([], self.host.state.pending_trigger_batches)
        self.assertEqual(("S1", "S2"), enqueue_captured_reflexive_trigger(
            self.host, self.parent, self.child, source_id="source",
            occurrences=ReflexiveOccurrences("S0", ("a", "b")),
        ))
        self.assertEqual("S3", enqueue_captured_reflexive_trigger(
            self.host, self.parent, self.child, source_id="source",
        ))
