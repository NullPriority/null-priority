import unittest
from dataclasses import replace
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.engine import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.attacked_player_life import attacked_life
from quorune.trigger_targeting import exchange_choice_actor
from quorune.turn_history import last_turn_action_count
from quorune.turn_priority_owner import commit_confirmed_concession


class DepartureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)
        cls.prepared = {}

    def table(self):
        game = make_session(*self.assets, players=4, seed=10403, auto_pass_empty=False,
                            prepared_rules_by_players=self.prepared)
        keep_all(game)
        game.engine.permissions.invalidate_current()
        return game.engine

    def test_nomination(self):
        host = self.table()
        item = StackItem("source", "S99", "triggered_ability", "A", "Exchange",
                         context={"trigger_target_selection_pending": True})
        schema = {"entry_exchange_target": {"controller": "D", "types": ["artifact"]}}
        self.assertEqual(exchange_choice_actor(host, item, schema), "D")
        host._eliminate_players(["D"], reason="conceded")
        host.state.stack.append(item)
        with patch.object(host, "_stack_target_schema", return_value=schema), \
                patch.object(host, "_public_target_schema", return_value={"legal_refs": ["T1"]}), \
                patch("quorune.trigger_targeting.stack_targeting_source", return_value=None):
            self.assertTrue(host._begin_pending_trigger_target_selection())
            decision = host.permissions.close_decision()
            self.assertEqual(decision.actors, ["A"])
            self.assertEqual(set(decision.continuation["candidates"]), {"B", "C"})
            self.assertNotIn("target_schema", decision.payload_by_actor["A"])
            decision.responses["A"] = {"action": "choose", "player": "A"}
            with self.assertRaises(GameRuleError):
                host._dispatch_completed_decision(decision)
            self.assertNotIn("exchange_nomination", item.context)
            decision.responses["A"]["player"] = "C"
            host._dispatch_completed_decision(decision)
            self.assertEqual(host.state.pending_decision.actors, ["C"])
            self.assertEqual(exchange_choice_actor(host, item, schema), "C")
            host.state.players["C"].in_game = False
            with self.assertRaises(GameRuleError):
                exchange_choice_actor(host, item, schema)

    def test_repair283_actor_DepartureTests_successor(self):
        host = self.table()
        host.state.turn_order = list("DCBA")
        host._eliminate_players(["A", "D"], reason="conceded")
        self.assertEqual(host._next_active_after("A"), "C")
        with self.assertRaises(GameRuleError):
            host._next_active_after("unknown")

    def test_shared_history(self):
        host = self.table()
        state = host.state
        state.config = replace(state.config, format_name="two_headed_giant",
                               giant_teams=dict(zip("ABCD", "xxyy")))
        state.active_player = "A"
        host._record_turn_history("spell_cast", actor="B", object_incarnation="example")
        before = authoritative_state_hash(state)
        life = attacked_life(host, "B")
        with self.assertRaisesRegex(RuntimeError, "abort"), host.transaction():
            commit_confirmed_concession(host, "B", {"confirm_concede": True})
            self.assertCountEqual(host.active_seats, "CD")
            self.assertEqual(state.departed_life, {"A": life, "B": life})
            self.assertEqual(last_turn_action_count(state, "B", "spell_cast"), 1)
            self.assertEqual(last_turn_action_count(state, "A", "spell_cast"), 0)
            raise RuntimeError("abort")
        self.assertEqual(before, authoritative_state_hash(host.state))
