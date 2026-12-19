"""Focused tests for Batch 8 Wave 5 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.static_land_animation import static_land_animation_handler
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting_additional_costs import FixedZoneChangeAdditionalCost
from quorune.rules.named_sacrifice_cost_model import (
    NAMED_SACRIFICE_CAPABILITY,
    NAMED_SACRIFICE_COST_VERSION,
    NAMED_SACRIFICE_NAME_FIELD,
    named_creature_sacrifice_predicate,
)
from quorune.rules.named_sacrifice_costs import named_sacrifice_payload_dependencies

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch8Wave5CardTests(unittest.TestCase):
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

    def test_b8w5_ambush_commander_controlled_subtype_land_animation(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Ambush Commander", 2)
        static = programs[0]
        self.assertEqual(static.provenance.get("template_id"), "static-fixed-land-animation-v1")
        handler = static.handlers[0]
        self.assertEqual(handler["target"]["controller"], "source_controller")
        self.assertEqual(handler["target"]["predicate"]["subtypes_all"], ["forest"])
        self.assertEqual(
            handler["modifier"]["type_operations"],
            [
                {"op": "add_types", "field": "card_types", "values": ["Creature"]},
                {"op": "add_types", "field": "subtypes", "values": ["Elf"]},
            ],
        )
        self.assertEqual(handler["modifier"]["base_power"], 1)
        self.assertEqual(handler["modifier"]["base_toughness"], 1)
        self.assertEqual(handler["modifier"]["color_operations"], [{"op": "set_colors", "values": ["G"]}])
        self.assertIn("continuous.characteristics.fixed_public_setting", static.capability_dependencies)

        # Fail-closed: unsupported land subtype or temporary duration stays rejected.
        self.assertIsNone(static_land_animation_handler("Deserts you control are 1/1 green Elf creatures that are still lands."))
        self.assertIsNone(static_land_animation_handler("Forests you control are 1/1 green Elf creatures until end of turn."))
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("Forests you control", "Deserts you control"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b8w5_bubbling_cauldron_single_named_creature_sacrifice(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Bubbling Cauldron", 2)
        second = programs[1]
        self.assertEqual(second.provenance.get("template_id"), "actual-opponent-life-transfer-v1")
        self.assertIn(NAMED_SACRIFICE_CAPABILITY, second.capability_dependencies)
        choice = second.cost_schema["choices"][0]
        self.assertEqual(choice["n"], 1)
        self.assertEqual(choice["sacrifice_schema_version"], NAMED_SACRIFICE_COST_VERSION)
        self.assertEqual(choice[NAMED_SACRIFICE_NAME_FIELD], "Festering Newt")
        self.assertIn(NAMED_SACRIFICE_CAPABILITY, named_sacrifice_payload_dependencies(choice))

        # Fail-closed: counts other than 1 or 6 remain rejected.
        descriptor = {
            "kind": "zone_change",
            "operation": "sacrifice_one",
            "count": 2,
            "predicate": named_creature_sacrifice_predicate().to_dict(),
            "schema_version": NAMED_SACRIFICE_COST_VERSION,
            NAMED_SACRIFICE_NAME_FIELD: "Festering Newt",
        }
        with self.assertRaises(ValueError):
            FixedZoneChangeAdditionalCost.from_descriptor(descriptor)
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("Sacrifice a creature named Festering Newt", "Sacrifice two creatures named Festering Newt"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
