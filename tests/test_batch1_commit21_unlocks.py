"""Commit #21 Rust unlocks: FixedEffectPaymentModel sacrifice 2..5, discard excluded_types, Blood token."""

import unittest

from quorune.carddb import CardDatabase
from quorune.fixed_effect_payment import FixedEffectPaymentSpec
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit21RustUnlockTests(unittest.TestCase):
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

    def test_commit21_sacrifice_two_to_five_cluster_exact_and_bounded(self):
        for name in ("Cosmic Larva", "Rathi Dragon", "Mold Demon", "Primeval Force"):
            with self.subTest(card=name):
                ir = self._compile_pinned(name)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)

        jokulmorder = self._compile_pinned("Jokulmorder")
        self.assertFalse(any("unless you sacrifice five lands" in r.text for r in jokulmorder.material_residuals))

        land_query = ObjectQuerySpec(zones=("battlefield",), controller="$controller", types_all=("land",), known_to_actor=True)
        for amount in (2, 3, 5):
            spec = FixedEffectPaymentSpec("sacrifice", amount=amount, schema_version=2, predicate=land_query)
            self.assertEqual(amount, spec.amount)
        for bad_amount in (0, 6):
            with self.assertRaises(ValueError):
                FixedEffectPaymentSpec("sacrifice", amount=bad_amount, schema_version=2, predicate=land_query)
        with self.assertRaises(ValueError):
            FixedEffectPaymentSpec("sacrifice", amount=2, schema_version=6, predicate=land_query)

    def test_commit21_discard_excluded_types_drekavac_exact_and_bounded(self):
        ir = self._compile_pinned("Drekavac")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        noncreature = ObjectQuerySpec(
            zones=("hand",), owner="$controller", excluded_types=("creature",), known_to_actor=True,
        )
        spec = FixedEffectPaymentSpec("discard", amount=1, schema_version=2, predicate=noncreature)
        self.assertEqual(("creature",), spec.predicate.excluded_types)
        bad_excluded = ObjectQuerySpec(
            zones=("hand",), owner="$controller", excluded_types=("instant",), known_to_actor=True,
        )
        with self.assertRaises(ValueError):
            FixedEffectPaymentSpec("discard", amount=1, schema_version=2, predicate=bad_excluded)

    def test_commit21_blood_token_falkenrath_forebear_exact_and_bounded(self):
        ir = self._compile_pinned("Falkenrath Forebear")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        blood_query = ObjectQuerySpec(
            zones=("battlefield",), controller="$controller", subtypes_all=("blood",), token=True, known_to_actor=True,
        )
        spec = FixedEffectPaymentSpec("sacrifice", amount=2, schema_version=2, predicate=blood_query)
        self.assertEqual(("blood",), spec.predicate.subtypes_all)
        bogus_query = ObjectQuerySpec(
            zones=("battlefield",), controller="$controller", subtypes_all=("notarealtoken",), token=True, known_to_actor=True,
        )
        with self.assertRaises(ValueError):
            FixedEffectPaymentSpec("sacrifice", amount=2, schema_version=2, predicate=bogus_query)


if __name__ == "__main__":
    unittest.main()
