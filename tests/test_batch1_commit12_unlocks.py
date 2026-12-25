"""Commit #12 Rust unlocks: Duchess Wayward Tavernkeep, Lord of the Forsaken, Corrupted Crossroads."""

from types import SimpleNamespace
import unittest

from _quorune_rules_native import ActivationPriceCompiler

from quorune.carddb import CardDatabase
from quorune.mana_restrictions import mana_restriction_allows, spell_mana_spend_context, with_spell_spend_colors
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.selected_counter_costs import selected_permanent_counter_payments
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit12RustUnlockTests(unittest.TestCase):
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

    def test_duchess_wayward_tavernkeep_quest_counter_cost_exact_and_filtered(self):
        self.assertEqual(
            "permanent:quest",
            ActivationPriceCompiler.selected_any_counter_payer(
                "Remove a quest counter from a permanent you control"
            ),
        )
        ir = self._compile_pinned("Duchess, Wayward Tavernkeep")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        cards = {
            "q": SimpleNamespace(
                object_id="q", logical_object_id="q@1", ref="Q", controller="A", zone="battlefield",
                phased_out=False, counters={"quest": 1, "charge": 2},
            ),
            "other": SimpleNamespace(
                object_id="other", logical_object_id="other@1", ref="O", controller="A", zone="battlefield",
                phased_out=False, counters={"+1/+1": 3},
            ),
        }
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": SimpleNamespace(zones={"battlefield": ["q", "other"]})}),
        )
        paid = [
            (card.ref, payment.removals[0][0])
            for card, payment in selected_permanent_counter_payments(host, "A", card_type="permanent:quest")
        ]
        self.assertEqual([("Q", "quest")], paid)

    def test_lord_of_the_forsaken_graveyard_mana_exact_and_restricted(self):
        ir = self._compile_pinned("Lord of the Forsaken")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        instant_ctx = spell_mana_spend_context("Instant")
        gy_ctx = with_spell_spend_colors(instant_ctx, (), cast_flags="G", nonhand=True)
        hand_ctx = with_spell_spend_colors(instant_ctx, (), cast_flags="", nonhand=False)
        exile_ctx = with_spell_spend_colors(instant_ctx, (), cast_flags="", nonhand=True)
        self.assertTrue(mana_restriction_allows("graveyard_spell_only", gy_ctx))
        self.assertFalse(mana_restriction_allows("graveyard_spell_only", hand_ctx))
        self.assertFalse(mana_restriction_allows("graveyard_spell_only", exile_ctx))
        self.assertFalse(mana_restriction_allows("graveyard_spell_only", "mana-activate-ability-v1"))

    def test_corrupted_crossroads_devoid_mana_exact_and_restricted(self):
        ir = self._compile_pinned("Corrupted Crossroads")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        creature_ctx = spell_mana_spend_context("Creature — Eldrazi")
        devoid_ctx = with_spell_spend_colors(creature_ctx, (), cast_flags="V")
        plain_ctx = with_spell_spend_colors(creature_ctx, (), cast_flags="")
        self.assertTrue(mana_restriction_allows("devoid_spell_only", devoid_ctx))
        self.assertFalse(mana_restriction_allows("devoid_spell_only", plain_ctx))
        self.assertFalse(mana_restriction_allows("devoid_spell_only", "mana-activate-ability-v1"))


if __name__ == "__main__":
    unittest.main()
