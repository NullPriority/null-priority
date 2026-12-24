import unittest

from common import keep_all, load_assets, make_session


class PlayerLossBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared = {}

    def setUp(self):
        self.session = make_session(
            self.db, self.first, self.second, players=4, seed=70405,
            auto_pass_empty=False, prepared_rules_by_players=self.prepared,
        )
        keep_all(self.session)
        self.engine = self.session.engine
        self.players = self.engine.state.players

    def assert_survivors(self, *seats):
        self.engine._stabilize()
        self.assertCountEqual(seats, self.engine.active_seats)
        self.assertFalse(self.engine.state.game_over)

    def test_life_boundary(self):
        self.players["B"].life = 1
        self.players["C"].life = 0
        self.players["D"].life = -1
        self.assert_survivors("A", "B")

    def test_poison_boundary(self):
        self.assertEqual(10, self.engine.state.config.poison_to_lose)
        self.players["B"].poison = 9
        self.players["C"].poison = 10
        self.players["D"].poison = 11
        self.assert_survivors("A", "B")

    def test_final_card_then_failed_draw(self):
        player = self.players["B"]
        for card in list(player.zones["library"])[1:]:
            self.engine.move_card(card, "exile", log=False, semantic_events=False)
        self.assertEqual(1, len(self.engine.draw("B")))
        self.assertFalse(player.zones["library"])
        self.assertFalse(player.attempted_empty_draw)
        self.assert_survivors("A", "B", "C", "D")
        self.assertEqual([], self.engine.draw("B"))
        self.assertTrue(player.attempted_empty_draw)
        self.assertTrue(player.in_game)
        self.assert_survivors("A", "C", "D")

    def test_mixed_losses_after_partial_draw(self):
        for card in list(self.players["C"].zones["library"])[1:]:
            self.engine.move_card(card, "exile", log=False, semantic_events=False)
        self.players["B"].life = 0
        self.players["D"].poison = 10
        self.assertEqual(1, len(self.engine.draw("C", count=2)))
        self.assertTrue(self.players["C"].attempted_empty_draw)
        self.assertCountEqual("ABCD", self.engine.active_seats)
        self.assertFalse(self.engine.state.game_over)
        self.engine._stabilize()
        self.assertCountEqual(["A"], self.engine.active_seats)
        self.assertTrue(self.engine.state.game_over)
        self.assertEqual("A", self.engine.state.winner)
        self.assertFalse(self.engine.state.draw)
