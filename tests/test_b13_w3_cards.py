"""Focused tests for Batch 13 Wave 3 plural-die, Vehicle-ETB, and plural combat-damage unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.source_self_effect_templates import normalized_source_event_line
from quorune.oracle_ir import _source_self_zone_trigger_match, compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch13Wave3CardTests(unittest.TestCase):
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

    def test_b13w3_the_duras_sisters_plural_die_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("The Duras Sisters", 1)
        self.assertEqual(programs[0].provenance.get("template_id"), "create-fixed-creature-token-v2")
        self.assertEqual(programs[0].event, "creature.dies.self")

        # Fail-closed: singular "this creature die," and foreign names must not match.
        self.assertIsNone(
            _source_self_zone_trigger_match("When this creature die, draw a card.", card_name="The Duras Sisters")
        )
        self.assertIsNone(
            _source_self_zone_trigger_match("When Other Sisters die, draw a card.", card_name="The Duras Sisters")
        )
        mut = replace(record, oracle_text=record.oracle_text.replace("When The Duras Sisters die,", "When Other Sisters die,"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b13w3_sky_cycle_vehicle_etb_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Sky Cycle", 3)
        self.assertTrue(any(p.event == "permanent.enter.self" for p in programs))
        match = _source_self_zone_trigger_match("When this Vehicle enters, draw a card.", card_name="Sky Cycle")
        self.assertIsNotNone(match)
        self.assertEqual(match.group("event").casefold(), "enters")

        # Fail-closed: singular "this Vehicle enter," must be rejected.
        self.assertIsNone(
            _source_self_zone_trigger_match("When this Vehicle enter, draw a card.", card_name="Sky Cycle")
        )
        mut = replace(record, oracle_text=record.oracle_text.replace("When this Vehicle enters,", "When another Vehicle enters,"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b13w3_falcon_and_redwing_plural_combat_damage_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Falcon and Redwing", 2)
        trig = programs[1]
        self.assertEqual(
            trig.provenance.get("template_id"),
            "fixed-counter-source-combat-damage-player-trigger-v1",
        )

        # Fail-closed: plural "deal combat damage to a player" rejected on "this creature" subject.
        self.assertIsNone(
            normalized_source_event_line(
                "Whenever this creature deal combat damage to a player, draw a card.",
                source_name="Falcon and Redwing",
            )
        )
        self.assertEqual(
            normalized_source_event_line(
                "Whenever Falcon and Redwing deal combat damage to a player, draw a card.",
                source_name="Falcon and Redwing",
            ),
            "Whenever this creature deals combat damage to a player, draw a card.",
        )
        mut = replace(record, oracle_text=record.oracle_text.replace("Whenever Falcon and Redwing deal", "Whenever Other Heroes deal"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
