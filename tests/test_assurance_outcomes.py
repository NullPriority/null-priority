import unittest
from pinned_heading import check_heading

from common import keep_all, load_assets, make_session
from quorune.semantic_runtime.intents import EliminatePlayersIntent, WinGameIntent


class OutcomeCategoryTests(unittest.TestCase):
    def test_win_category(self):
        check_heading(
            self,
            "104.2", "abcd", 329, 39,
            "6f85669474df3cf7a8940e026f00912ff67ab11417a2e5df563575bde26395d7",
        )

    def test_draw_category(self):
        check_heading(
            self,
            "104.4", "abcdefghi", 363, 49,
            "8d68057858a034c63bd10e649c7950cff3c1d91075a24d18d60bcbcef182ac5a",
        )


class OutcomeIntentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared = {}

    def setUp(self):
        game = make_session(
            self.db, self.first, self.second, players=4, seed=1043,
            auto_pass_empty=False, prepared_rules_by_players=self.prepared,
        )
        keep_all(game)
        self.engine = game.engine
        self.state = game.state

    def lose(self, *seats):
        self.engine.player_outcome_intent(EliminatePlayersIntent("A", seats, "Effect loss"))

    def test_lose_then_attempt_win_for_departed_and_live_players(self):
        self.lose("B")
        self.assertFalse(self.state.players["B"].in_game)
        self.assertCountEqual("ACD", self.engine.active_seats)
        self.engine.player_outcome_intent(WinGameIntent("A", "B"))
        self.assertFalse(self.state.game_over)
        self.assertIsNone(self.state.winner)
        self.engine.player_outcome_intent(WinGameIntent("A", "C"))
        self.assertTrue(self.state.game_over)
        self.assertEqual("C", self.state.winner)
        self.assertFalse(self.state.draw)
        self.assertIsNone(self.state.priority_player)
        self.assertEqual(1, sum(event.code == "game.win" for event in self.state.events))

    def test_only_remaining_players_lose_together(self):
        self.lose("D")
        self.assertCountEqual("ABC", self.engine.active_seats)
        self.assertFalse(self.state.game_over)
        self.lose("A", "B", "C")
        self.assertFalse(self.engine.active_seats)
        self.assertTrue(self.state.game_over)
        self.assertTrue(self.state.draw)
        self.assertIsNone(self.state.winner)
        codes = [event.code for event in self.state.events]
        self.assertNotIn("game.win", codes)
        self.assertEqual(1, codes.count("game.draw"))
