"""Commit #9: Ion Storm unlock and batched IdentitySnapshot checkpoint parity."""

from types import SimpleNamespace
import unittest

from _quorune_rules_native import ActivationPriceCompiler

from quorune.carddb import CardDatabase
from quorune.designated_construction import IdentitySnapshot
from quorune.model import (
    _CARD_CHECKPOINT_LAYOUT,
    _CARD_MEMBERS,
    CardInstance,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.selected_counter_costs import selected_permanent_counter_payments
from quorune.transaction_snapshot import (
    borrow_checkpoint_card_batch,
    finish_checkpoint_card_rows,
)
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit9UnlockAndPerfTests(unittest.TestCase):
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

    def test_ion_storm_plus_or_charge_counter_cost_exact_and_filtered(self):
        self.assertEqual(
            "permanent:+1/+1|charge",
            ActivationPriceCompiler.selected_any_counter_payer(
                "Remove a +1/+1 counter or a charge counter from a permanent you control"
            ),
        )
        ir = self._compile_pinned("Ion Storm")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        cards = {
            "p1": SimpleNamespace(
                object_id="p1", logical_object_id="p1@1", ref="P1", controller="A", zone="battlefield",
                phased_out=False, counters={"+1/+1": 1, "flying": 1},
            ),
            "p2": SimpleNamespace(
                object_id="p2", logical_object_id="p2@1", ref="P2", controller="A", zone="battlefield",
                phased_out=False, counters={"charge": 2, "stun": 1},
            ),
            "p3": SimpleNamespace(
                object_id="p3", logical_object_id="p3@1", ref="P3", controller="A", zone="battlefield",
                phased_out=False, counters={"flying": 1, "loyalty": 3},
            ),
        }
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": SimpleNamespace(zones={"battlefield": ["p1", "p2", "p3"]})}),
        )
        paid = [
            (card.ref, payment.removals[0][0])
            for card, payment in selected_permanent_counter_payments(
                host, "A", card_type="permanent:+1/+1|charge",
            )
        ]
        self.assertEqual([("P1", "+1/+1"), ("P2", "charge")], paid)

    def test_checkpoint_card_batch_matches_python_with_identity_snapshot(self):
        c1 = CardInstance(
            object_id="obj-1",
            ref="R1",
            oracle_id="00000000-0000-4000-8000-000000000001",
            printed_name="Plain Witness",
            owner="A",
            controller="A",
            zone="battlefield",
            initial_identity=IdentitySnapshot("00000000-0000-4000-8000-000000000001", ("B", "R", "U")),
        )
        c2 = CardInstance(
            object_id="obj-2",
            ref="R2",
            oracle_id="00000000-0000-4000-8000-000000000002",
            printed_name="Empty Identity",
            owner="A",
            controller="A",
            zone="hand",
            initial_identity=None,
        )
        cards = {"obj-1": c1, "obj-2": c2}
        batch = borrow_checkpoint_card_batch(
            cards, CardInstance, _CARD_MEMBERS, _CARD_CHECKPOINT_LAYOUT,
            identity_type=IdentitySnapshot,
        )
        self.assertIsNotNone(batch)
        rows, pending, _ = batch
        # Both cards must stay completely inside the Rust batch (zero Python fallback!).
        self.assertIsNone(pending)
        fast = finish_checkpoint_card_rows(cards, CardInstance, False, batch)
        expected = {k: v.to_dict(copy_payload=False) for k, v in cards.items()}
        self.assertEqual(expected, fast)
        self.assertEqual(
            {"oracle_id": "00000000-0000-4000-8000-000000000001", "printed": ["B", "R", "U"]},
            fast["obj-1"]["initial_identity"],
        )

        # Fail-closed check: non-None chosen falls back to Python and raises ValueError.
        bad_id = IdentitySnapshot("00000000-0000-4000-8000-000000000003", ())
        bad = CardInstance(
            object_id="obj-3",
            ref="R3",
            oracle_id="00000000-0000-4000-8000-000000000003",
            printed_name="Chosen Witness",
            owner="A",
            controller="A",
            zone="command",
            initial_identity=bad_id,
        )
        object.__setattr__(bad_id, "chosen", "R")
        bad_batch = borrow_checkpoint_card_batch(
            {"obj-3": bad}, CardInstance, _CARD_MEMBERS, _CARD_CHECKPOINT_LAYOUT,
            identity_type=IdentitySnapshot,
        )
        self.assertIsNotNone(bad_batch[1])
        with self.assertRaises(ValueError):
            finish_checkpoint_card_rows({"obj-3": bad}, CardInstance, False, bad_batch)


if __name__ == "__main__":
    unittest.main()
