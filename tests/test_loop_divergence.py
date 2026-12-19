from types import SimpleNamespace
import unittest

from quorune.mandatory_loop_model import LINKED_EXILE_LOOP_FAMILY, LoopDecision, LoopTrace, MandatoryLinkedLoopWatch
from quorune.trigger_targeting import record_linked_loop_decision


class LoopTests(unittest.TestCase):
    def test_fragmented_turn_order_and_private_replay(self):
        trace = LoopTrace(("C", "B", "C"), (("A", False),))
        for active, diverges in (("A", "B"), ("C", "C"), ("D", "B")):
            for attempt in (trace, LoopTrace.from_dict(trace.to_dict())):
                self.assertEqual(LoopDecision(False, diverges),
                                 attempt.adjudicate(turn_order="ABCD", active_player=active))
        with self.assertRaises(ValueError):
            trace.adjudicate(turn_order="ABD", active_player="A")

    def test_unless_answers_do_not_force_optional_exit(self):
        for choices, expected in (((), True), ((("B", False), ("C", False)), True),
                                  ((("B", False), ("C", True)), False)):
            trace = LoopTrace(unless_answers=choices)
            replay = LoopTrace.from_dict(trace.to_dict())
            self.assertEqual(LoopDecision(expected), replay.adjudicate(turn_order="ABCD", active_player="A"))
        for invalid in (None, 0, 1, "decline"):
            with self.assertRaises(ValueError):
                LoopTrace.from_dict({"independent_actors": [], "unless_answers": [["A", invalid]]})

    def test_outside_removal_is_voluntary_and_breaks_proof(self):
        watch, _ = MandatoryLinkedLoopWatch(schema_version=2).observe("a" * 64, "S1")
        state = SimpleNamespace(mandatory_linked_loop=watch)
        decision = SimpleNamespace(kind="priority", responses={"C": {"action": "pass"}})
        record_linked_loop_decision(state, decision)
        resumed = MandatoryLinkedLoopWatch.from_dict(state.mandatory_linked_loop.to_dict())
        self.assertTrue(resumed.observe("a" * 64, "S2")[1])
        decision.responses["C"] = {"action": "cast"}
        record_linked_loop_decision(state, decision)
        self.assertIsNone(state.mandatory_linked_loop.cursor)
        self.assertFalse(state.mandatory_linked_loop.observe("a" * 64, "S2")[1])

    def test_only_fresh_recurrence_can_compel_divergence(self):
        initial, _ = MandatoryLinkedLoopWatch().observe("a" * 64, "S1")
        trace = LoopTrace(("C", "B"))

        def observe(cursor, choices):
            return initial.observe_trace(
                "a" * 64, cursor, family=LINKED_EXILE_LOOP_FAMILY,
                trace=choices, turn_order=("A", "B", "C", "D"), active_player="A",
            )

        self.assertEqual((initial, None), observe("S1", trace))
        self.assertEqual((initial.cleared(), LoopDecision(False, "B")), observe("S2", trace))
        self.assertEqual((initial.cleared(), LoopDecision(False)),
                         observe("S2", LoopTrace(unless_answers=(("C", True),))))
        self.assertEqual((initial, LoopDecision(True)), observe("S2", LoopTrace()))
        self.assertEqual("S1", initial.cursor)
