"""Commit #6 Rust unlocks: Curator Beastie, Raphael the Muscle, and 'this Class' damage source."""

from types import SimpleNamespace
import unittest

from _quorune_rules_native import OutcomeTemplates, SourceQualifiedDamageDouble

from quorune.carddb import CardDatabase
from quorune.compiler.damage_templates import FixedDamageRecipient, fixed_damage_effect_template
from quorune.compiler.external_entry_counters import external_entry_counter_handler
from quorune.external_entry_counter_model import (
    EXTERNAL_COLORLESS_COLORS,
    EXTERNAL_COLORLESS_FIXED_TWO_VERSION,
    ExternalEntryCounterSourceSnapshot,
    ExternalEntryCounterSpec,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.applicability import condition_matches
from quorune.replacement_effects import AffectedObject, ReplaceableEvent
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.external_entry_counters import snapshot_external_entry_counter_source
from quorune.rules.source_qualified_damage_double import (
    SourceQualifiedDamageDoubleHandler,
    current_counter_source_ids,
    requires_counter_source_ids,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.damage_replacements import DamageReplacementSourceContext
from quorune.semantic_runtime.external_entry_counters import ExternalEntryCounterHandler
from common import resolve_pinned_card_db
from capability_registry_support import compile_pinned_card


class Batch1Commit6RustUnlockTests(unittest.TestCase):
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

    def test_curator_beastie_colorless_entry_counters_closed_and_filtered(self):
        ir = self._compile_pinned("Curator Beastie")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        text = "Colorless creatures you control enter with two additional +1/+1 counters on them."
        template_id, descriptor, _ = external_entry_counter_handler(text, source_name="Curator Beastie")
        self.assertEqual("external-colorless-two-entry-counter-v1", template_id)
        self.assertEqual(EXTERNAL_COLORLESS_FIXED_TWO_VERSION, descriptor["entry_counter"]["schema_version"])
        self.assertEqual("fixed_two", descriptor["entry_counter"]["amount_source"])

        # Negative validation checks: fixed_two cannot leak into v1/v2 or accept subtype/mutant flags.
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(amount_source="fixed_two", schema_version=1)
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(amount_source="fixed_two", schema_version=2)
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(amount_source="fixed_one", schema_version=EXTERNAL_COLORLESS_FIXED_TWO_VERSION)
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(
                amount_source="fixed_two", required_subtype="elf", schema_version=EXTERNAL_COLORLESS_FIXED_TWO_VERSION,
            )
        with self.assertRaises(ValueError):
            ExternalEntryCounterSpec(
                amount_source="fixed_two", add_mutant=True, schema_version=EXTERNAL_COLORLESS_FIXED_TWO_VERSION,
            )

        source = SimpleNamespace(
            object_id="cb-1", logical_object_id="cb-1@1", controller="A", zone="battlefield", phased_out=False,
        )
        snap = snapshot_external_entry_counter_source(SimpleNamespace(), source, descriptor)
        self.assertEqual(2, snap.amount)

        handler = ExternalEntryCounterHandler()
        with self.assertRaises(SemanticNodeError):
            handler.source_replacement_effect(
                descriptor, source_ref="CB", source_controller="A", component_id="c1",
                source_context=ExternalEntryCounterSourceSnapshot("cb-1", "cb-1@1", "A", 1),
            )

        effect = handler.source_replacement_effect(
            descriptor, source_ref="CB", source_controller="A", component_id="c1", source_context=snap,
        )
        self.assertIsNotNone(effect)
        self.assertEqual({"contains_none": list(EXTERNAL_COLORLESS_COLORS)}, thaw_value(effect.conditions["object_colors"]))
        self.assertEqual(2, effect.operations[0].amount)

        def _event(obj_ref, controller, object_types, object_colors):
            payload = {
                "destination": "battlefield",
                "destination_controller": controller,
                "object_ref": obj_ref,
                "object_types": object_types,
            }
            if object_colors is not None:
                payload["object_colors"] = object_colors
            return ReplaceableEvent(
                event_id=f"ev:{obj_ref}",
                kind="zone.change",
                affected_player=None,
                affected_object=AffectedObject(object_id=obj_ref, owner=controller, controller=controller),
                payload=payload,
            )

        self.assertTrue(condition_matches(effect.conditions, _event("E1", "A", ["creature", "eldrazi"], [])))
        self.assertFalse(condition_matches(effect.conditions, _event("E2", "A", ["creature", "elf"], ["G"])))
        self.assertFalse(condition_matches(effect.conditions, _event("E3", "A", ["artifact"], [])))
        self.assertFalse(condition_matches(effect.conditions, _event("E4", "B", ["creature"], [])))
        # Missing object_colors fails closed (never assumed colorless).
        self.assertFalse(condition_matches(effect.conditions, _event("E5", "A", ["creature"], None)))

    def test_raphael_the_muscle_damage_double_with_counters_closed(self):
        ir = self._compile_pinned("Raphael, the Muscle")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        text = "Double all damage that creatures you control with counters on them would deal."
        template_id, descriptor, _ = SourceQualifiedDamageDouble.compile(text)
        self.assertEqual("static-double-creature-source-with-counters-v1", template_id)
        self.assertTrue(requires_counter_source_ids(descriptor))

        cards = {
            "plus": SimpleNamespace(
                object_id="plus", logical_object_id="plus@1", zone="battlefield",
                phased_out=False, controller="A", counters={"+1/+1": 1},
            ),
            "stun": SimpleNamespace(
                object_id="stun", logical_object_id="stun@1", zone="battlefield",
                phased_out=False, controller="A", counters={"stun": 2},
            ),
            "zero": SimpleNamespace(
                object_id="zero", logical_object_id="zero@1", zone="battlefield",
                phased_out=False, controller="A", counters={"+1/+1": 0},
            ),
            "empty": SimpleNamespace(
                object_id="empty", logical_object_id="empty@1", zone="battlefield",
                phased_out=False, controller="A", counters={},
            ),
            "phased": SimpleNamespace(
                object_id="phased", logical_object_id="phased@1", zone="battlefield",
                phased_out=True, controller="A", counters={"+1/+1": 1},
            ),
            "opp": SimpleNamespace(
                object_id="opp", logical_object_id="opp@1", zone="battlefield",
                phased_out=False, controller="B", counters={"+1/+1": 1},
            ),
        }
        ids = current_counter_source_ids(SimpleNamespace(cards=cards), "A")
        self.assertEqual({"plus@1", "stun@1"}, set(ids))

        handler = SourceQualifiedDamageDoubleHandler()
        empty_ctx = DamageReplacementSourceContext(
            source_ref="RAPH", source_controller="A", component_id="c1", qualified_damage_counter_ids=(),
        )
        self.assertEqual((), handler.lower(descriptor, empty_ctx))

        ctx = DamageReplacementSourceContext(
            source_ref="RAPH", source_controller="A", component_id="c1", qualified_damage_counter_ids=ids,
        )
        (effect,) = handler.lower(descriptor, ctx)
        self.assertEqual({"in": list(ids)}, thaw_value(effect.conditions["source_logical_object_id"]))
        self.assertEqual({"contains_all": ["creature"]}, thaw_value(effect.conditions["source_characteristics"]))
        self.assertEqual({"eq": "A"}, thaw_value(effect.conditions["source_controller"]))

        def _damage(logical_id, controller, characteristics):
            return ReplaceableEvent(
                event_id=f"dmg:{logical_id}",
                kind="damage",
                affected_player="D",
                affected_object=None,
                payload={
                    "amount": 2,
                    "source_controller": controller,
                    "source_logical_object_id": logical_id,
                    "source_characteristics": characteristics,
                },
            )

        self.assertTrue(condition_matches(effect.conditions, _damage("plus@1", "A", ["creature"])))
        self.assertTrue(condition_matches(effect.conditions, _damage("stun@1", "A", ["creature"])))
        self.assertFalse(condition_matches(effect.conditions, _damage("empty@1", "A", ["creature"])))
        self.assertFalse(condition_matches(effect.conditions, _damage("zero@1", "A", ["creature"])))
        self.assertFalse(condition_matches(effect.conditions, _damage("opp@1", "B", ["creature"])))
        # Non-creature with counters must NOT be doubled.
        self.assertFalse(condition_matches(effect.conditions, _damage("plus@1", "A", ["artifact"])))

    def test_fixed_damage_source_kind_supports_this_class(self):
        self.assertEqual("class", OutcomeTemplates.fixed_damage_source_kind("this Class"))
        tpl = fixed_damage_effect_template(
            "this Class deals 2 damage to each opponent.", card_name="Cool but Rude",
        )
        self.assertIsNotNone(tpl)
        self.assertEqual("class", tpl.source_kind)
        self.assertEqual(2, tpl.amount)
        self.assertIs(FixedDamageRecipient.EACH_OPPONENT, tpl.recipient)

        ir = self._compile_pinned("Cool but Rude")
        n4 = next(n for n in ir.faces[0].nodes if n.node_id == "front:n4")
        self.assertTrue(n4.exact, n4)


if __name__ == "__main__":
    unittest.main()
