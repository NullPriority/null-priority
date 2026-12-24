import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.engine import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.turn_priority_owner import commit_confirmed_concession
from quorune.zone_transitions import ZoneTransitionOwner


class DepartureCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()
        cls.addClassCleanup(cls.assets[0].close)
        cls.prepared = {}

    def table(self):
        game = make_session(*self.assets, players=4, seed=10403,
                            auto_pass_empty=False, prepared_rules_by_players=self.prepared)
        keep_all(game)
        return game.engine

    def test_repair281_commands_DepartureCommands_absent_recipient(self):
        host = self.table()
        commit_confirmed_concession(host, "D", {"confirm_concede": True})
        from quorune.token_creation import create_distributed_tokens, create_token_batch
        before = authoritative_state_hash(host.state)
        self.assertEqual(create_token_batch(host, "D", tokens=({"name": "Soldier"}, {"name": "Bird"})), [])
        self.assertEqual(create_distributed_tokens(host, ("D",), token={"name": "Bird", "quantity": 1}, stack_ref="S1", reason="copy"), [])
        self.assertEqual(host.create_token("D", name="Soldier"), [])
        with self.assertRaises(GameRuleError):
            host.create_token("unknown", name="Soldier")
        item = StackItem("source", "S99", "activated_ability", "B", "Ability")
        with self.assertRaises(GameRuleError):
            host._copy_stack_item(controller="D", target=item, targets=(),
                                  target_groups={}, reason="copy")
        self.assertEqual(before, authoritative_state_hash(host.state))
        self.assertEqual(len(host.create_token("B", name="Soldier",
                                              characteristics={"type_line": "Token Creature",
                                                               "power": "1", "toughness": "1"})), 1)

    def test_departure_roster(self):
        host = self.table()
        host.state.turn_order = list("DCBA")
        host.state.priority_player = "D"
        host.create_token("D", name="Soldier", characteristics={
            "type_line": "Token Creature", "power": "1", "toughness": "1"})
        original = ZoneTransitionOwner.move_card
        observed = []

        def inspect(owner, oid, zone, **kwargs):
            if zone == "outside":
                observed.append(set(host.active_seats))
            return original(owner, oid, zone, **kwargs)

        before = authoritative_state_hash(host.state)
        with self.assertRaisesRegex(RuntimeError, "rollback"), host.transaction():
            with patch.object(ZoneTransitionOwner, "move_card", inspect):
                host._eliminate_players(["D", "C", "D"], reason="conceded")
            self.assertTrue(observed)
            self.assertTrue(all(row == {"A", "B"} for row in observed))
            self.assertEqual(host.state.priority_player, "B")
            self.assertEqual(set(host.state.departed_life), {"C", "D"})
            raise RuntimeError("rollback")
        self.assertEqual(before, authoritative_state_hash(host.state))
