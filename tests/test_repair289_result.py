import unittest

from quorune.mandatory_loop_model import LINKED_EXILE_LOOP_FAMILY, MandatoryLinkedLoopWatch
from quorune.trigger_targeting import _observe_mandatory_position
from tests import test_repair274_integrated_result as results


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.fixture = results.ResultIntegrationTests()

    def offer(self, engine, seat):
        engine.permissions.invalidate_current()
        engine.state.priority_player = seat
        decision = engine._issue_priority(seat)
        tokens = [cap for cap in engine.state.capabilities.values()
                  if cap.decision_id == decision.decision_id and not cap.consumed]
        self.assertTrue(tokens)
        return tokens

    def test_repair289_result_ResultTests_terminal(self):
        for result in ("win", "draw"):
            engine = self.fixture.engine()
            tokens = self.offer(engine, "E")
            self.fixture.apply_result(engine, result=result, **({"losses": ["B"]} if result == "win" else {}))
            self.assertTrue(engine.state.game_over)
            self.assertEqual(result == "draw", engine.state.draw)
            self.assertIsNone(engine.state.pending_decision)
            self.assertTrue(all(cap.consumed for cap in tokens))

    def test_repair289_result_ResultTests_scope(self):
        for seat, successor in (("A", "C"), ("E", "E")):
            engine = self.fixture.engine(True)
            tokens = self.offer(engine, seat)
            self.fixture.apply_result(engine, result="draw")
            self.assertEqual(list("ABF"), engine.state.eliminated_players)
            self.assertEqual(successor, engine.state.priority_player)
            self.assertTrue(all(cap.consumed for cap in tokens))
            self.assertIsNone(engine.state.pending_decision)
            self.assertEqual([successor], engine._issue_priority(successor).actors)

    def test_repair289_result_ResultTests_loop(self):
        engine = self.fixture.engine(True)
        tokens = self.offer(engine, "B")
        engine.state.mandatory_linked_loop = MandatoryLinkedLoopWatch(schema_version=2)

        def observe(cursor):
            return _observe_mandatory_position(
                engine, "a" * 64, cursor, family=LINKED_EXILE_LOOP_FAMILY,
                reason="mandatory recurrence", controllers=lambda: ("B", "A", "B"),
            )

        self.assertFalse(observe("S1"))
        self.assertFalse(any(cap.consumed for cap in tokens))
        self.assertTrue(observe("S2"))
        self.assertEqual(list("ABCF"), engine.state.eliminated_players)
        self.assertEqual("D", engine.state.priority_player)
        self.assertTrue(all(cap.consumed for cap in tokens))
        self.assertEqual(["D"], engine._issue_priority("D").actors)
