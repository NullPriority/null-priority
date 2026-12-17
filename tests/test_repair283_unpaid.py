import unittest
from unittest.mock import patch

from tests import test_repair275_integrated_opening as opening
from quorune.cost_payments import pay_for_cost
from quorune.effect_runtime.player_life_exchange import _resolve_pair
from quorune.errors import GameRuleError
from quorune.life_state import LifeStateError, pay_life_costs, prepare_life_payment
from quorune.mana import ManaPlanError
from quorune.mana_payment_continuations import resume_mana_choice_capable_priority_action


class InterruptedPayment(unittest.TestCase):
    setUp = opening.PrivateOpening.setUp
    start = opening.PrivateOpening.start

    def test_repair283_unpaid_InterruptedPayment_departure(self):
        engine = self.start().engine
        engine.state.players["A"].in_game = False
        with self.assertRaisesRegex(GameRuleError, "no longer active"):
            pay_for_cost(engine, "A", {}, {})
        with self.assertRaises(LifeStateError):
            prepare_life_payment(engine, "A", 0)
        with patch("quorune.mana_payment_continuations.execute_mana_choice_capable_priority_action") as execute:
            with self.assertRaisesRegex(GameRuleError, "no longer active"):
                resume_mana_choice_capable_priority_action(
                    engine, seat="A", action="combat_block_payment", response={"_mana_payment_id": "block1"},
                )
            execute.assert_not_called()

    def test_repair283_unpaid_InterruptedPayment_consent(self):
        engine = self.start().engine
        refusal = {"allow_mana_abilities": False}
        with patch.object(engine, "available_mana_sources", side_effect=AssertionError):
            with self.assertRaises(ManaPlanError):
                pay_for_cost(engine, "A", {"G": 1}, refusal)
            engine._add_mana_to_pool("A", {"G": 1}, source_ref=None)
            receipt = pay_for_cost(engine, "A", {"G": 1}, refusal)
            self.assertFalse(receipt.activations)
            self.assertFalse(engine.state.players["A"].mana_pool.get("G"))

    def test_locked_requests(self):
        engine = self.start().engine
        pay_life_costs(engine, (("A", 25),))

        def offers(first):
            row = ["A", first]
            yield row
            row[:] = ["B", 3]
            yield row

        with self.assertRaises(LifeStateError):
            pay_life_costs(engine, offers(3))
        self.assertEqual([5, 5], [engine.state.players[p].life for p in "AB"])
        result = pay_life_costs(engine, offers(2))
        self.assertEqual([("A", 3), ("B", 0)], [(r.player, r.after) for r in result])

    def test_repair283_unpaid_InterruptedPayment_pair(self):
        engine = self.start().engine
        pay_life_costs(engine, (("A", 5),))
        kwargs = dict(effect={}, actor="A", reason="exchange")
        self.assertIsNone(_resolve_pair(engine, ("A", "B"), **kwargs))
        self.assertEqual({"A": 30, "C": 25}, _resolve_pair(engine, ("A", "C"), **kwargs))
        self.assertEqual([30, 30, 25, 25], [engine.state.players[p].life for p in "ABCD"])
