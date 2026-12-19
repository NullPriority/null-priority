import unittest
from dataclasses import replace
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.record import authoritative_state_hash
from quorune.state_based_actions import player_loss_seats


class DepartureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared = {}

    def table(self, **config):
        game = make_session(self.db, self.first, self.second, players=4, seed=10403,
                            auto_pass_empty=False, prepared_rules_by_players=self.prepared)
        keep_all(game)
        game.engine.state.config = replace(game.engine.state.config, **config)
        return game.engine

    def test_coalition_individual_losses_and_shared_life(self):
        host = self.table(format_name="archenemy_commander", archenemy_seat="A")
        players = host.state.players
        def losses():
            return set(player_loss_seats(host.state, host.active_seats))
        players["B"].attempted_empty_draw = True
        players["C"].commander_damage_received["one"] = 20
        players["D"].poison = 9
        self.assertEqual(losses(), {"B"})
        players["C"].commander_damage_received["one"] = 21
        players["D"].poison = 10
        self.assertEqual(losses(), set("BCD"))
        players["B"].attempted_empty_draw = False
        players["C"].commander_damage_received.clear()
        self.assertEqual(losses(), {"D"})
        for seat in "BCD":
            players[seat].life = 0
        self.assertEqual(losses(), set("BCD"))

    def test_giant_concession_rollback(self):
        host = self.table(format_name="two_headed_giant",
                          giant_teams=dict(zip("ABCD", "xyxy")))
        before = authoritative_state_hash(host.state)
        with self.assertRaisesRegex(RuntimeError, "abort"), host.transaction():
            host._eliminate_players(["C"], reason="conceded")
            self.assertCountEqual(host.active_seats, "BD")
            self.assertTrue(host.state.game_over)
            self.assertIn(host.state.winner, "BD")
            raise RuntimeError("abort")
        self.assertEqual(before, authoritative_state_hash(host.state))
        host._eliminate_players(["C"], reason="conceded")
        self.assertCountEqual(host.active_seats, "BD")

    def test_archenemy_team_includes_departed_ally(self):
        host = self.table(format_name="archenemy", archenemy_seat="A")
        host._eliminate_players(["B"], reason="conceded")
        self.assertFalse(host.state.game_over)
        with patch.object(host, "_log", wraps=host._log) as log:
            host._eliminate_players(["A"], reason="conceded")
        win, = [call for call in log.call_args_list if call.args[1] == "game.win"]
        self.assertCountEqual(win.args[3]["winners"], "BCD")
        self.assertIn(host.state.winner, "CD")
