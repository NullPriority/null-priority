"""Commit #14 Rust unlocks: Diplomatic Escort, Corrupted Resolve, Charging Tuskodon."""

from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.applicability import condition_matches
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_qualified_damage_double import (
    SourceQualifiedDamageDoubleHandler,
    requires_chosen_subtype,
    requires_counter_source_ids,
)
from quorune.stack_counter import (
    CONTROLLER_POISONED_COUNTER_FIELD,
    bind_controller_poisoned_counter,
)
from quorune.stack_spell_targeting import StackSpellTargetPredicate
from quorune.native_rules import native
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit14RustUnlockTests(unittest.TestCase):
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

    def test_diplomatic_escort_stack_targets_creature_exact_and_filtered(self):
        ir = self._compile_pinned("Diplomatic Escort")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        pred = StackSpellTargetPredicate.STACK_CREATURE
        self.assertTrue(pred.includes_abilities)

        def _type_parts(type_line):
            parts = {token.lower() for token in type_line.replace("—", " ").split()}
            return (parts, set(), set())

        host = SimpleNamespace(
            _effective_card_data=lambda obj: {"type_line": obj.type_line},
            _type_parts=_type_parts,
        )
        creature = SimpleNamespace(type_line="Creature — Human", controller="B")
        artifact = SimpleNamespace(type_line="Artifact", controller="B")
        self.assertTrue(native.native_stack_subject_matches(pred.value, host, creature, lambda *_: None, "A", None))
        self.assertFalse(native.native_stack_subject_matches(pred.value, host, artifact, lambda *_: None, "A", None))
        self.assertFalse(native.native_stack_subject_matches(pred.value, host, "B", lambda *_: None, "A", None))

    def test_corrupted_resolve_controller_poisoned_exact_and_gated(self):
        ir = self._compile_pinned("Corrupted Resolve")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        raw = {"op": "counter_stack_target", "stack": "$target.0", CONTROLLER_POISONED_COUNTER_FIELD: 1}
        effect = {"op": "counter_stack_target", "stack": "S:1"}

        def _host(poison_amount):
            return SimpleNamespace(
                state=SimpleNamespace(
                    stack=[SimpleNamespace(ref="S:1", kind="spell", controller="B")],
                    players={"B": SimpleNamespace(poison=poison_amount, energy=0, counters={})},
                ),
            )

        self.assertEqual(effect, bind_controller_poisoned_counter(_host(1), SimpleNamespace(controller="A"), raw, effect))
        self.assertIsNone(bind_controller_poisoned_counter(_host(0), SimpleNamespace(controller="A"), raw, effect))

    def test_charging_tuskodon_self_combat_player_double_exact_and_filtered(self):
        ir = self._compile_pinned("Charging Tuskodon")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        handler = SourceQualifiedDamageDoubleHandler()
        desc = {
            "handler_id": handler.handler_id,
            "schema_version": 1,
            "event": "damage",
            "condition": {"scope": "self_combat_damage_to_player"},
            "modification": {"multiplier": 2, "additional": 0},
        }
        self.assertFalse(requires_counter_source_ids(desc))
        self.assertFalse(requires_chosen_subtype(desc))

        ctx = SimpleNamespace(source_ref="CT", source_controller="A", component_id="ct:0")
        effects = handler.lower(desc, ctx)
        self.assertEqual(1, len(effects))
        cond = thaw_value(effects[0].conditions)
        self.assertEqual({"eq": "CT"}, cond["source"])
        self.assertEqual({"eq": True}, cond["combat"])
        self.assertEqual({"eq": "player"}, cond["target_kind"])
        self.assertTrue(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 4, "source_controller": "A", "source": "CT", "combat": True, "target_kind": "player",
        })))
        self.assertFalse(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 4, "source_controller": "A", "source": "CT", "combat": False, "target_kind": "player",
        })))
        self.assertFalse(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 4, "source_controller": "A", "source": "CT", "combat": True, "target_kind": "creature",
        })))
        self.assertFalse(condition_matches(effects[0].conditions, SimpleNamespace(payload={
            "amount": 4, "source_controller": "A", "source": "OTHER", "combat": True, "target_kind": "player",
        })))


if __name__ == "__main__":
    unittest.main()
