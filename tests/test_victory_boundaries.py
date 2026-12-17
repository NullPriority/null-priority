import unittest

from common import keep_all, load_assets, make_session
from quorune.record import authoritative_state_hash


class VictoryBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared = {}

    def setUp(self):
        self.session = make_session(
            self.db, self.first, self.second, players=4, seed=1043,
            auto_pass_empty=False, prepared_rules_by_players=self.prepared,
        )
        keep_all(self.session)
        self.state = self.session.state

    def concede(self, confirmed):
        return self.session.act("pilot:A", {
            "action_id": "concede", "choices": {"confirm_concede": confirmed},
        })

    def assert_outcome(self, winner=None, draw=False):
        closed = winner is not None or draw
        self.assertEqual(closed, self.state.game_over)
        self.assertEqual(winner, self.state.winner)
        self.assertEqual(draw, self.state.draw)
        codes = [event.code for event in self.state.events]
        self.assertEqual(int(draw), codes.count("game.draw"))
        self.assertEqual(int(winner is not None), codes.count("game.win"))
        if closed:
            self.assertIsNone(self.state.priority_player)
            self.assertIsNone(self.state.pending_decision)

    def test_concession_leaves_three_then_last_opponent_departure_ends_game(self):
        before = authoritative_state_hash(self.state)
        self.assertFalse(self.concede(False).ok)
        self.assertEqual(before, authoritative_state_hash(self.session.state))
        result = self.concede(True)
        self.assertTrue(result.ok, result.summary)
        self.state = self.session.state
        self.assertFalse(self.state.players["A"].in_game)
        self.assertCountEqual(["B", "C", "D"], self.session.engine.active_seats)
        self.assert_outcome()
        self.state.players["B"].life = 0
        self.session.engine._stabilize()
        self.assertCountEqual(["C", "D"], self.session.engine.active_seats)
        self.assert_outcome()
        self.state.players["C"].life = 0
        self.session.engine._stabilize()
        self.assertEqual(["D"], list(self.session.engine.active_seats))
        self.assert_outcome(winner="D")

    def test_no_survivor_never_awards_transient_victory(self):
        for player in self.state.players.values():
            player.life = 0
        self.assert_outcome()
        self.session.engine._stabilize()
        self.assertFalse(self.session.engine.active_seats)
        self.assert_outcome(draw=True)
