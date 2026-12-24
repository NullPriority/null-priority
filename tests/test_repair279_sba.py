import unittest

from quorune.mandatory_loop_model import LINKED_EXILE_LOOP_FAMILY, MandatoryLinkedLoopWatch
from quorune.model import StackItem
from quorune.regeneration import create_regeneration_shield
from quorune.trigger_targeting import _observe_mandatory_position
from tests import test_repair274_integrated_result as results
from tests import test_regeneration_rules as regeneration


class PassTests(unittest.TestCase):
    def setUp(self):
        self.fixture = results.ResultIntegrationTests()

    def test_suspended_loss(self):
        game = self.fixture.engine()
        state = game.state
        state.players["B"].life = 0
        state.stack.extend([
            StackItem("one", "S1", "triggered_ability", "A", "first",
                      context={"currently_resolving": True}),
            StackItem("two", "S2", "triggered_ability", "A", "second"),
        ])
        self.assertTrue(game._stabilize())
        self.assertIn("B", game.active_seats)
        state.stack.clear()
        state.players["B"].life = 2
        game._stabilize()
        self.assertIn("B", game.active_seats)
        state.players["B"].life = 0
        game._stabilize()
        self.assertEqual(["B"], state.eliminated_players)

    def test_departure_breaks_cycle(self):
        for limited in (False, True):
            for order in (("A", "B"), ("B", "A")):
                game = self.fixture.engine(limited)
                state = game.state
                state.mandatory_linked_loop = MandatoryLinkedLoopWatch(schema_version=2)

                def observe(ref):
                    return _observe_mandatory_position(
                        game, "a" * 64, ref, family=LINKED_EXILE_LOOP_FAMILY,
                        reason="forced recurrence", controllers=lambda: order,
                    )

                self.assertFalse(observe("S1"))
                game._eliminate_players(["D"], reason="conceded")
                self.assertIsNone(state.mandatory_linked_loop.cursor)
                self.assertFalse(observe("S2"))
                self.assertEqual(["D"], state.eliminated_players)
                self.assertTrue(observe("S3"))
                self.assertEqual(["E"] if limited else [], list(game.active_seats))
                self.assertEqual(not limited, state.draw)

    def test_draw_clears_witness(self):
        for limited in (False, True):
            game = self.fixture.engine(limited)
            state = game.state
            state.mandatory_linked_loop = MandatoryLinkedLoopWatch(schema_version=2)
            self.assertFalse(_observe_mandatory_position(
                game, "b" * 64, "S1", family=LINKED_EXILE_LOOP_FAMILY,
                reason="first occurrence", controllers=lambda: ("A",),
            ))
            self.fixture.apply_result(game, result="draw")
            self.assertIsNone(state.mandatory_linked_loop.cursor)
            self.assertEqual(list("CDE") if limited else [], list(game.active_seats))
            self.assertEqual(not limited, state.game_over)

    def test_one_destruction(self):
        fixtures = regeneration.RegenerationRuntimeTests
        fixtures.setUpClass()
        self.addCleanup(fixtures.tearDownClass)
        helper = fixtures()
        session = helper.session(7011903, players=4)
        helper.prepare_priority(session)
        card = helper.add_skeleton(session)
        for _ in range(2):
            create_regeneration_shield(session.engine, card.ref, actor="A",
                                       reason="regenerate", logical_object_id=card.logical_object_id)
        card.marked_damage = 8
        card.deathtouch_damage = True
        session.engine._stabilize()
        self.assertEqual(("battlefield", 1, 0, False),
                         (card.zone, card.regeneration_shields, card.marked_damage, card.deathtouch_damage))
        session.engine._stabilize()
        self.assertEqual(1, card.regeneration_shields)
