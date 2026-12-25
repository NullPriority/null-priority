"""Commit #16 Rust unlocks: Celestial Flare and Dystopia."""

import unittest

from quorune.carddb import CardDatabase
from quorune.object_predicate import (
    PermanentStatePredicateSpec,
    permanent_state_predicate_matches,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit16RustUnlockTests(unittest.TestCase):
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

    def test_celestial_flare_attacking_or_blocking_sacrifice_exact_and_matched(self):
        ir = self._compile_pinned("Celestial Flare")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        spec = PermanentStatePredicateSpec(attacking_or_blocking=True)
        self.assertEqual(spec, PermanentStatePredicateSpec.from_dict(spec.to_dict()))
        self.assertTrue(permanent_state_predicate_matches(
            spec, counters={}, entered_this_turn=False, tapped=False, attacking=True, blocking=False,
        ))
        self.assertTrue(permanent_state_predicate_matches(
            spec, counters={}, entered_this_turn=False, tapped=False, attacking=False, blocking=True,
        ))
        self.assertTrue(permanent_state_predicate_matches(
            spec, counters={}, entered_this_turn=False, tapped=False, attacking=True, blocking=True,
        ))
        self.assertFalse(permanent_state_predicate_matches(
            spec, counters={}, entered_this_turn=False, tapped=False, attacking=False, blocking=False,
        ))

    def test_dystopia_upkeep_green_or_white_sacrifice_exact(self):
        ir = self._compile_pinned("Dystopia")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)


if __name__ == "__main__":
    unittest.main()
