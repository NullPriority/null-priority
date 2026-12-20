"""Focused tests for Batch 13 Wave 1 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.abilities import ActivatedAbility
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.activated_mana_nodes import _activated_effect_material
from quorune.compiler.connive_templates import fixed_connive_effect_template
from quorune.compiler.public_cast_cost_modifiers import public_cast_cost_modifier_v2_template
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.connive_capability_shapes import fixed_connive_node_capabilities
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


class Batch13Wave1CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def _compile_and_bind_strict(self, name: str, expected_programs: int):
        record = self.db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", f"{name}: {[r.text for f in ir.faces for r in f.residuals]}")
        for face in ir.faces:
            self.assertEqual(face.residuals, ())
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), expected_programs)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], f"{name}: {bound}")
            self.assertEqual(bound["blockers"], [])
        return record, ir, programs

    def test_b13w1_sawtooth_thresher_counter_removal_pronoun_pump(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Sawtooth Thresher", 2)
        pump = programs[1]
        self.assertEqual(pump.provenance.get("template_id"), "fixed-source-characteristics-until-end-of-turn-v1")
        self.assertEqual(pump.effects[0]["power"], 4)
        self.assertEqual(pump.effects[0]["toughness"], 4)

        # Fail-closed: pronoun is NOT rewritten when cost does not explicitly name "from this creature".
        no_source = ActivatedAbility(
            ability_id="test:1",
            line_index=0,
            oracle_line="{2}: It gets +4/+4 until end of turn.",
            cost_text="{2}",
            effect_text="It gets +4/+4 until end of turn.",
            zones=("battlefield",),
            mana={"GENERIC": 2},
        )
        self.assertEqual(_activated_effect_material(no_source, source_name="Sawtooth Thresher"), "It gets +4/+4 until end of turn.")

        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("Remove two +1/+1 counters from this creature:", "{2}:"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b13w1_sokka_swordmaster_subtype_count_cost_reduction(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Sokka, Swordmaster", 3)
        cost_mod = programs[1]
        self.assertEqual(cost_mod.provenance.get("template_id"), "public-fixed-spell-cost-modifier-v1")
        modifier = cost_mod.handlers[0]["modifier"]
        self.assertEqual(modifier["mana_adjustment"], {"GENERIC": -1})
        self.assertEqual(modifier["multiplier"]["kind"], "object_count")
        self.assertEqual(modifier["multiplier"]["queries"][0]["query"]["subtypes_all"], ["ally"])
        # CR 109.2: "for each Ally you control" counts any permanent with subtype Ally, not only creatures.
        self.assertEqual(modifier["multiplier"]["queries"][0]["query"]["types_all"], [])

        # Fail-closed: non-canonical subtype rejected.
        self.assertIsNone(
            public_cast_cost_modifier_v2_template(
                "Equipment spells you cast cost {1} less to cast for each Blorbo you control.",
                source_name="Sokka, Swordmaster",
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("for each Ally you control", "for each Blorbo you control"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b13w1_valentina_allegra_de_fontaine_subtype_target_connive(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Valentina Allegra de Fontaine", 2)
        connive = programs[1]
        self.assertEqual(connive.provenance.get("template_id"), "fixed-connive-v1")
        self.assertEqual(
            connive.target_schema,
            {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "count": 1,
                "subtypes_any": ["hero"],
                "controller_relation": "you",
            },
        )
        self.assertIn("hand.connive.fixed_count", connive.capability_dependencies)
        self.assertIn("target.revalidate_resolution", connive.capability_dependencies)

        # Fail-closed: unknown subtype, opponent relation, or extra qualifiers rejected.
        self.assertIsNone(
            fixed_connive_effect_template(
                "Target Blorbo you control connives.",
                source_name="Valentina Allegra de Fontaine",
                source_is_permanent=True,
            )
        )
        self.assertIsNone(
            fixed_connive_effect_template(
                "Target Hero an opponent controls connives.",
                source_name="Valentina Allegra de Fontaine",
                source_is_permanent=True,
            )
        )
        self.assertEqual(
            fixed_connive_node_capabilities(
                effects=connive.effects,
                target_schema={**connive.target_schema, "controller_relation": "opponent"},
                mechanic_ids=connive.coverage,
            ),
            (),
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("Target Hero you control", "Target Hero an opponent controls"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
