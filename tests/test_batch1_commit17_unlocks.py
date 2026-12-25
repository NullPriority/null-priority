"""Commit #17 unlocks: Silkwrap and Hidden Dragonslayer via direct_target qualifier-order fix."""

import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit17UnlocksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        cls.pinned_db = resolve_pinned_card_db()

    def _compile_pinned(self, name):
        with CardDatabase(self.pinned_db) as db:
            row = db.connection.execute(
                "SELECT oracle_id FROM cards WHERE name = ? LIMIT 1", (name,)
            ).fetchone()
            self.assertIsNotNone(row, name)
            return compile_pinned_card(
                self.registry, db.by_oracle_id(row[0]),
                compile_card_fn=compile_oracle_card,
            )

    def test_direct_permanent_target_spec_strips_trailing_controller_relation_in_both_orders(self):
        trailing = direct_permanent_target_spec("target creature with mana value 3 or less an opponent controls")
        leading = direct_permanent_target_spec("target creature an opponent controls with mana value 3 or less")
        self.assertIsNotNone(trailing)
        self.assertEqual(trailing, leading)
        self.assertEqual("opponent", trailing.controller_relation)
        self.assertEqual(3, trailing.mana_value_max)

        power_trailing = direct_permanent_target_spec("target creature with power 4 or greater an opponent controls")
        self.assertIsNotNone(power_trailing)
        self.assertEqual("opponent", power_trailing.controller_relation)
        self.assertEqual(4, power_trailing.numeric_characteristic.value)

    def test_silkwrap_compiles_exact_via_controller_order_fix(self):
        ir = self._compile_pinned("Silkwrap")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

    def test_hidden_dragonslayer_compiles_exact_via_controller_order_fix(self):
        ir = self._compile_pinned("Hidden Dragonslayer")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)


if __name__ == "__main__":
    unittest.main()
