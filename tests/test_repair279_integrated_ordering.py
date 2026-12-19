import unittest
from unittest.mock import patch

from tests import test_repair274_integrated_result as results
from tests import test_regeneration_rules as regeneration
from quorune.mandatory_loop_model import LINKED_EXILE_LOOP_FAMILY, MandatoryLinkedLoopWatch
from quorune.trigger_targeting import _observe_mandatory_position


class OrderingTests(unittest.TestCase):
    def test_pending_or_failed_plan(self):
        game = results.ResultIntegrationTests().engine()
        game.state.players["B"].life = 0
        with patch("quorune.engine.prepare_state_based_pass", side_effect=[None, ValueError("plan")]):
            self.assertTrue(game._stabilize())
            self.assertIn("B", game.active_seats)
            with self.assertRaisesRegex(ValueError, "plan"):
                game._stabilize()
            self.assertIn("B", game.active_seats)
        game._stabilize()
        self.assertEqual(["B"], game.state.eliminated_players)

    def test_simultaneous_pass(self):
        fixtures = regeneration.RegenerationRuntimeTests
        fixtures.setUpClass()
        self.addCleanup(fixtures.tearDownClass)
        helper = fixtures()
        session = helper.session(7011903, players=4)
        helper.prepare_priority(session)
        card = helper.add_skeleton(session)
        game = session.engine
        card.marked_damage = 8
        game.state.players["B"].life = 0
        seen = []
        eliminate = game._eliminate_players

        def observe(seats, *, reason):
            seen.append(card.zone)
            eliminate(seats, reason=reason)

        with patch.object(game, "_eliminate_players", observe):
            game._stabilize()
        self.assertEqual(["graveyard"], seen)
        self.assertEqual(["B"], game.state.eliminated_players)

    def test_loop_then_scoped_draw(self):
        fixture = results.ResultIntegrationTests()
        for limited in (False, True):
            game = fixture.engine(limited)
            game.state.mandatory_linked_loop = MandatoryLinkedLoopWatch(schema_version=2)

            def observe(cursor):
                return _observe_mandatory_position(
                    game, "c" * 64, cursor, family=LINKED_EXILE_LOOP_FAMILY,
                    reason="recurrence", controllers=lambda: ("A",),
                )

            self.assertFalse(observe("S1"))
            self.assertFalse(observe("S1"))
            self.assertTrue(observe("S2"))
            self.assertEqual(list("CDE") if limited else [], list(game.active_seats))

    def test_draw_after_departure(self):
        fixture = results.ResultIntegrationTests()
        game = fixture.engine(True)
        game._eliminate_players(["B"], reason="conceded")
        fixture.apply_result(game, result="draw")
        self.assertEqual(list("CDE"), list(game.active_seats))
        self.assertFalse(game.state.game_over)
