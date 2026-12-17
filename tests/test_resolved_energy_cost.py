import unittest

from quorune.semantic_runtime.resolved_energy_cost import (
    energy_alternative_cost, positive_energy_choice,
)
from quorune.semantic_runtime.energy_payment import PayEnergyIntent


class EnergyCostTests(unittest.TestCase):
    def test_raptor(self):
        self.assertEqual((), energy_alternative_cost("A", 0, 0, "cast"))
        self.assertEqual((PayEnergyIntent("A", "A", 2, "cast"),),
                         energy_alternative_cost("A", 3, 2, "cast"))
        for amount in (None, -1, True, 4, 2.0):
            with self.assertRaises(ValueError):
                energy_alternative_cost("A", 3, amount, "cast")

    def test_aetherkite(self):
        self.assertEqual(PayEnergyIntent("A", "A", 5, "entry"),
                         positive_energy_choice("A", 5, 5, "entry"))
        for amount in (0, -1, True, 6, 2.0):
            with self.assertRaises(ValueError):
                positive_energy_choice("A", 5, amount, "entry")

    def test_live_payment_stale_balance_and_replay(self):
        from types import SimpleNamespace
        from quorune.energy_payment import execute_energy_payment
        from quorune.errors import GameRuleError

        def run(cost):
            log = []
            payer = SimpleNamespace(energy=3, poison=1, counters={})
            other = SimpleNamespace(energy=4, poison=2, counters={})
            host = SimpleNamespace(state=SimpleNamespace(players={"A": payer, "B": other}),
                                   _log=lambda *a, **k: log.append((a, k)))
            execute_energy_payment(host, cost)
            with self.assertRaises(GameRuleError):
                execute_energy_payment(host, cost)
            self.assertEqual((1, 1, 4, 1), (payer.energy, payer.poison, other.energy, len(log)))
            return log

        for intent in (positive_energy_choice("A", 3, 2, "entry"),
                       *energy_alternative_cost("A", 3, 2, "cast")):
            self.assertEqual(run(intent), run(intent))

    def test_entry_composition_required(self):
        from test_public_query_effect_amounts import query_amount_record
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        prefix = "When this creature enters, you get {E}{E} (two energy counters). Then "
        for i, tail in enumerate((
            "if you cast it from your hand, exile cards from the top of your library until you exile a nonland card. "
            "You may cast that card by paying an amount of {E} equal to its mana value rather than paying its mana cost.",
            "you may pay one or more {E}. When you do, this creature deals that much damage to each other creature.",
        )):
            with self.subTest(tail=tail):
                ir = compile_oracle_card(query_amount_record(prefix + tail, suffix=365203091+i,
                    type_line="Creature — Cat"), capability_registry=load_default_capability_registry(),
                    capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
