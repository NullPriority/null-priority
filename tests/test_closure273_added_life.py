import unittest
from unittest.mock import Mock, patch

from quorune.effect_runtime.life_effects import (
    _apply_drain_opponent, _apply_lose_life_each_opponent,
    commit_prepared_life_effect_changes, prepare_life_effect_changes,
)
from quorune.errors import GameRuleError
from quorune.life_gain_permission import ResolvedLifeGainProhibition
from quorune.life_payment_log_model import LIFE_PAYMENT_LOG_VERSION
from quorune.life_state import (
    LifeChange, LifeStateError, available_life_for_payment, pay_life_cost, pay_life_costs,
)
from tests.test_impl247_28 import table


def prepare(host, *changes):
    return prepare_life_effect_changes(host, changes, effect={}, actor="C", reason="effect")


def lock(host):
    host.state.continuous_effects.append(ResolvedLifeGainProhibition(
        "e2", "source", 2, "A", ("A",), affected_player_relation="controller"))


class SharedLifeTests(unittest.TestCase):
    def test_prices(self):
        host = table()
        host._log = Mock()
        host.state.players["A"].life = host.state.players["B"].life = 5
        with self.assertRaisesRegex(LifeStateError, "Combined"):
            pay_life_costs(host, (("A", 3), ("B", 3)))
        host._log.assert_not_called()
        self.assertEqual(5, available_life_for_payment(host, "B"))
        paid = pay_life_costs(host, (("A", 2), ("B", 3)))
        self.assertEqual([("A", 5, 3), ("B", 3, 0)],
                         [(p.player, p.before, p.after) for p in paid])
        self.assertEqual([0, 0], [host.state.players[s].life for s in "AB"])
        host.state.players["A"].life = host.state.players["B"].life = -1
        self.assertEqual(-1, pay_life_cost(host, "B", 0).after)

    def test_modified_price(self):
        host = table()
        host.state.life_payment_log_version = LIFE_PAYMENT_LOG_VERSION
        host._log = Mock()
        with patch("quorune.semantic_runtime.life_replacements.loss_multiplier_payment",
                   return_value=(4, (("double", "source"),))):
            self.assertEqual(26, pay_life_cost(host, "B", 2).after)
        details = next(call.args[3] for call in host._log.call_args_list if call.args[1] == "life.pay")
        self.assertEqual((2, 4), (details["amount"], details["life_lost"]))
        host._log.reset_mock()
        with self.assertRaises(LifeStateError):
            pay_life_cost(host, "B", 27)
        host._log.assert_not_called()

    def test_recheck(self):
        host = table()
        changes = (LifeChange("B", 3), LifeChange("A", -2), LifeChange("C", 3))
        pending = prepare(host, *changes)
        lock(host)
        with self.assertRaisesRegex(GameRuleError, "permissions changed"):
            commit_prepared_life_effect_changes(host, pending)
        self.assertEqual([30] * 4, [p.life for p in host.state.players.values()])
        fresh = prepare(host, *changes)
        self.assertEqual([("C", 3)], [(t.player, t.requested_delta) for t in fresh.plan.transitions if t.requested_delta])
        with self.assertRaises(LifeStateError):
            pay_life_cost(host, "B", 1)
        self.assertEqual(30, pay_life_cost(host, "B", 0).after)

    def test_scope(self):
        for _ in range(2):
            host = table()
            host._log = Mock()
            with self.assertRaises(GameRuleError):
                _apply_drain_opponent(host, {"target": "B"}, actor="A",
                                      operation="drain_opponent", reason="effect")
            _apply_lose_life_each_opponent(host, {"amount": 2}, actor="A",
                                          operation="lose_life_each_opponent", reason="effect")
            self.assertEqual([30, 30, 26, 26], [host.state.players[s].life for s in "ABCD"])
            self.assertEqual(["C", "D"], host._log.call_args.args[3]["opponents"])
