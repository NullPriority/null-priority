"""Commit #11 Rust unlock: Sister of Silence."""

from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.counter_templates import targeted_counter_effect_template
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.stack_spell_copy_model import COPYABLE_STACK_ITEM_PREDICATE
from quorune.target_predicates import _spell_or_ability_target_matches
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit11RustUnlockTests(unittest.TestCase):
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

    def test_sister_of_silence_mixed_counter_exact_and_predicates(self):
        tpl = targeted_counter_effect_template(
            "Counter target instant spell, sorcery spell, activated ability, or triggered ability."
        )
        self.assertIsNotNone(tpl)
        self.assertEqual(COPYABLE_STACK_ITEM_PREDICATE, tpl.target_schema["predicate"])
        self.assertEqual(["spell", "ability"], tpl.target_schema["categories"])

        ir = self._compile_pinned("Sister of Silence")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        def _matches(kind, category, types):
            item = SimpleNamespace(kind=kind, context={})
            # native_mixed_stack_counter_matches checks isinstance(item, StackItem)
            row = {"zone": "stack", "category": category, "stack_item": item}
            return _spell_or_ability_target_matches(
                COPYABLE_STACK_ITEM_PREDICATE, row,
                types=set(types), supertypes=set(), colors=set(),
            )

        # Positive/negative via real StackItem instances
        def _real(kind, category, types):
            item = StackItem(
                stack_id=f"s:{kind}",
                ref=f"S:{kind}",
                kind=kind,
                controller="B",
                label="test",
            )
            row = {"zone": "stack", "category": category, "stack_item": item}
            return _spell_or_ability_target_matches(
                COPYABLE_STACK_ITEM_PREDICATE, row,
                types=set(types), supertypes=set(), colors=set(),
            )

        self.assertTrue(_real("spell", "spell", ["instant"]))
        self.assertTrue(_real("spell", "spell", ["sorcery"]))
        self.assertTrue(_real("activated_ability", "ability", []))
        self.assertTrue(_real("triggered_ability", "ability", []))
        self.assertFalse(_real("spell", "spell", ["creature"]))
        self.assertFalse(_real("spell", "spell", ["artifact"]))
        self.assertFalse(_real("spell", "spell", ["enchantment"]))
        self.assertFalse(_real("spell", "spell", ["planeswalker"]))
        # Non-StackItem object must fail closed
        self.assertFalse(_matches("spell", "spell", ["instant"]))


if __name__ == "__main__":
    unittest.main()
