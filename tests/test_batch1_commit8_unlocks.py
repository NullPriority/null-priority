"""Commit #8 Rust unlocks: Oath of Gideon, Blood Curdle, and Hexavus."""

from types import SimpleNamespace
import unittest

from _quorune_rules_native import ActivationPriceCompiler, native_controlled_creature_fixed_counter

from quorune.carddb import CardDatabase
from quorune.compiler.external_entry_counters import external_entry_counter_handler
from quorune.compiler.permanent_resolution_choices import permanent_resolution_choice_template
from quorune.counter_placement_targets import CONTROLLED_CREATURE_MENACE_COUNTER_CHOICE_VERSION
from quorune.external_entry_counter_model import (
    EXTERNAL_PLANESWALKER_LOYALTY_VERSION,
    ExternalEntryCounterSourceSnapshot,
    ExternalEntryCounterSpec,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.applicability import condition_matches
from quorune.replacement_effects import AffectedObject, ReplaceableEvent
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.external_entry_counters import snapshot_external_entry_counter_source
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.external_entry_counters import ExternalEntryCounterHandler
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit8RustUnlockTests(unittest.TestCase):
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

    def test_oath_of_gideon_planeswalker_loyalty_entry_closed(self):
        ir = self._compile_pinned("Oath of Gideon")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        text = "Each planeswalker you control enters with an additional loyalty counter on it."
        template_id, descriptor, _ = external_entry_counter_handler(text, source_name="Oath of Gideon")
        self.assertEqual("external-planeswalker-loyalty-entry-counter-v1", template_id)
        self.assertEqual(EXTERNAL_PLANESWALKER_LOYALTY_VERSION, descriptor["entry_counter"]["schema_version"])
        self.assertEqual("fixed_one_loyalty", descriptor["entry_counter"]["amount_source"])

        # Negative validation checks: fixed_one_loyalty cannot leak into other schema versions or accept qualifiers.
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(amount_source="fixed_one_loyalty", schema_version=1)
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(amount_source="fixed_one_loyalty", schema_version=3)
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(amount_source="fixed_one", schema_version=EXTERNAL_PLANESWALKER_LOYALTY_VERSION)
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(
                amount_source="fixed_one_loyalty", required_subtype="elf",
                schema_version=EXTERNAL_PLANESWALKER_LOYALTY_VERSION,
            )

        source = SimpleNamespace(
            object_id="oath-1", logical_object_id="oath-1@1", controller="A", zone="battlefield", phased_out=False,
        )
        snap = snapshot_external_entry_counter_source(SimpleNamespace(), source, descriptor)
        self.assertEqual(1, snap.amount)

        handler = ExternalEntryCounterHandler()
        with self.assertRaises(SemanticNodeError):
            handler.source_replacement_effect(
                descriptor, source_ref="OATH", source_controller="A", component_id="c1",
                source_context=ExternalEntryCounterSourceSnapshot("oath-1", "oath-1@1", "A", 2),
            )

        effect = handler.source_replacement_effect(
            descriptor, source_ref="OATH", source_controller="A", component_id="c1", source_context=snap,
        )
        self.assertEqual("loyalty", effect.operations[0].counter_name)
        self.assertEqual(1, effect.operations[0].amount)

        def _entry(ref, controller, types):
            return ReplaceableEvent(
                event_id=f"ev:{ref}", kind="zone.change", affected_player=None,
                affected_object=AffectedObject(object_id=ref, owner=controller, controller=controller),
                payload={
                    "destination": "battlefield", "destination_controller": controller,
                    "object_ref": ref, "object_types": types,
                },
            )

        self.assertTrue(condition_matches(effect.conditions, _entry("PW1", "A", ["planeswalker"])))
        self.assertFalse(condition_matches(effect.conditions, _entry("CR1", "A", ["creature"])))
        self.assertFalse(condition_matches(effect.conditions, _entry("PW2", "B", ["planeswalker"])))

    def test_blood_curdle_destroy_and_menace_counter_exact(self):
        self.assertEqual(("menace", 1), native_controlled_creature_fixed_counter(CONTROLLED_CREATURE_MENACE_COUNTER_CHOICE_VERSION))
        template_id, effects, target_schema, mechanics = permanent_resolution_choice_template(
            "Destroy target creature. Put a menace counter on a creature you control."
        )
        self.assertEqual("fixed-destroy-then-menace-counter-choice-v1", template_id)
        self.assertEqual("destroy", effects[0]["op"])
        self.assertEqual("menace", effects[1]["then"][0]["counter"])
        self.assertEqual(1, effects[1]["then"][0]["amount"])
        self.assertIsNotNone(target_schema)
        self.assertIn("menace", mechanics)

        ir = self._compile_pinned("Blood Curdle")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

    def test_hexavus_other_creature_counter_cost_exact_and_excludes_source(self):
        self.assertEqual(
            "other creature",
            ActivationPriceCompiler.selected_any_counter_payer("Remove a counter from another creature you control"),
        )
        ir = self._compile_pinned("Hexavus")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        # Verify runtime payment enumeration strictly excludes the source creature itself.
        from quorune.rules.selected_counter_costs import selected_permanent_counter_payments

        cards = {
            "hex": SimpleNamespace(
                object_id="hex", logical_object_id="hex@1", ref="HEX", controller="A", zone="battlefield",
                phased_out=False, counters={"+1/+1": 6},
            ),
            "ally": SimpleNamespace(
                object_id="ally", logical_object_id="ally@1", ref="ALLY", controller="A", zone="battlefield",
                phased_out=False, counters={"flying": 1},
            ),
            "opp": SimpleNamespace(
                object_id="opp", logical_object_id="opp@1", ref="OPP", controller="B", zone="battlefield",
                phased_out=False, counters={"+1/+1": 1},
            ),
        }
        player = SimpleNamespace(zones={"battlefield": ["hex", "ally"]})
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": player}),
            _effective_card_data=lambda card: {"type_line": "Creature — Construct"},
            _type_parts=lambda tl: ({"creature"}, set(), set()),
        )
        refs = [
            card.ref for card, _ in selected_permanent_counter_payments(
                host, "A", card_type="other creature", exclude_object_id="hex",
            )
        ]
        self.assertEqual(["ALLY"], refs)


if __name__ == "__main__":
    unittest.main()
