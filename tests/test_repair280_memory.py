import unittest
from dataclasses import replace

from common import keep_all, load_assets, make_session
from quorune.record import authoritative_state_hash
from quorune.rules.attacked_player_life import attacked_life
from quorune.rules.opponent_event_mana_payment import departed_payment_effects
from quorune.turn_history import last_turn_action_count
from quorune.turn_priority_owner import commit_confirmed_concession
from quorune.engine import GameRuleError


class MemoryTests(unittest.TestCase):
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

    def test_repair280_memory_MemoryTests_payer(self):
        host = self.table()
        effect = {"opponent_event_mana_payment_version": 1, "player": "D",
                  "declined_effects": [{"op": "draw", "player": "A"}]}
        host.state.players["D"].mana_pool = {"R": 9}
        self.assertIsNone(departed_payment_effects(host, effect))
        host._eliminate_players(["D"], reason="conceded")
        self.assertEqual(departed_payment_effects(host, effect), tuple(effect["declined_effects"]))
        with self.assertRaises(ValueError):
            departed_payment_effects(host, dict(effect, declined_effects="draw"))

    def test_repair280_memory_MemoryTests_boundary(self):
        host = self.table()
        state = host.state
        seat = state.active_player
        state.players[seat].life = 17
        host._record_turn_history("spell_cast", actor=seat, object_incarnation="example")
        host._eliminate_players([seat], reason="conceded")
        state.players[seat].life = 20
        self.assertEqual(attacked_life(host, seat), 17)
        self.assertEqual(last_turn_action_count(state, seat, "spell_cast"), 1)
        self.assertIn(seat, host.turn_steps._departure_expiry_players())
        host.turn_steps._visit_departed_turn_boundary(seat)
        self.assertEqual(last_turn_action_count(state, seat, "spell_cast"), 0)
        self.assertTrue(any(event.actor == seat for event in host._current_turn_history("spell_cast")))
        self.assertEqual(attacked_life(host, seat), 17)

    def test_repair280_memory_MemoryTests_team(self):
        host = self.table(format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "xyxy")))
        before = authoritative_state_hash(host.state)
        with self.assertRaises(GameRuleError):
            commit_confirmed_concession(host, "C", {"confirm_concede": False})
        self.assertEqual(before, authoritative_state_hash(host.state))
        with self.assertRaisesRegex(RuntimeError, "abort"), host.transaction():
            commit_confirmed_concession(host, "C", {"confirm_concede": True})
            self.assertEqual(set(host.state.departed_life), set("AC"))
            self.assertCountEqual(host.active_seats, "BD")
            raise RuntimeError("abort")
        self.assertEqual(before, authoritative_state_hash(host.state))

    def test_solo(self):
        host = self.table()
        seat = next(s for s in host.active_seats if s != host.state.priority_player)
        commit_confirmed_concession(host, seat, {"confirm_concede": True})
        self.assertNotIn(seat, host.active_seats)
        self.assertEqual(len(host.active_seats), 3)
        with self.assertRaises(GameRuleError):
            commit_confirmed_concession(host, seat, {"confirm_concede": True})
