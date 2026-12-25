"""Commit #22 unlocks: attacks-or-blocks source maintenance cluster."""

import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.source_maintenance_nodes import source_maintenance_template
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit22UnlocksTests(unittest.TestCase):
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

    def test_commit22_attacks_or_blocks_source_maintenance_cluster_exact(self):
        for name in (
            "Rotting Giant",
            "Treacherous Vampire",
            "Lesser Gargadon",
            "Daemogoth Titan",
            "Liberty Prime, Recharged",
            "Morkrut Necropod",
        ):
            with self.subTest(card=name):
                ir = self._compile_pinned(name)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)

    def test_commit22_attacks_or_blocks_template_binds_both_events_and_rejects_other_subjects(self):
        tmpl = source_maintenance_template(
            "Whenever this creature attacks or blocks, sacrifice it unless you exile a card from your graveyard.",
            card_name="Rotting Giant",
        )
        self.assertIsNotNone(tmpl)
        self.assertEqual("creature.attacks", tmpl.event)
        self.assertEqual(
            ["creature.attacks", "creature.blocks"],
            [sub["event"] for sub in tmpl.condition["event_subscriptions"]],
        )
        self.assertIn("trigger.subscription.fixed_multi_event", tmpl.extra_capabilities)
        self.assertIsNone(
            source_maintenance_template(
                "Whenever another creature attacks or blocks, sacrifice it unless you exile a card from your graveyard.",
                card_name="Rotting Giant",
            )
        )


if __name__ == "__main__":
    unittest.main()
