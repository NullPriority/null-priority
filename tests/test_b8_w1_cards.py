"""Focused tests for Batch 8 Wave 1 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.bound_effect_program_shapes import bound_effect_program_node_capabilities
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fixed_effect_clause_shapes import fixed_effect_clause_sequence_node_capabilities
from quorune.target_controller_information import TARGET_CONTROLLER_INFORMATION_CAPABILITY

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch8Wave1CardTests(unittest.TestCase):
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
        self.assertEqual(ir.status, "exact", f"{name}: {ir.faces[0].residuals}")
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

    def test_ozais_cruelty_damage_and_discard_target_player_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Ozai's Cruelty", 1)
        prog = programs[0]
        self.assertEqual(prog.provenance.get("template_id"), "bound-effect-program-v1")
        self.assertEqual([e["op"] for e in prog.effects], ["damage", "choose_cards_apnap"])
        self.assertEqual(prog.target_schema, {"zones": ["player"], "categories": ["player"], "count": 1})
        self.assertIn("choice.affected_player.fixed_discard", prog.capability_dependencies)
        self.assertIn("damage.result.player_life", prog.capability_dependencies)

        # Negative compiler mutation must not remain exact with unowned discard wording.
        mut = replace(record, oracle_text=record.oracle_text.replace("discards two cards", "reveals their hand"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Fail-closed shape check rejects mismatched player_relation values.
        bad_schema = {"zones": ["player"], "categories": ["player"], "player_relation": "controller", "count": 1}
        self.assertEqual(
            bound_effect_program_node_capabilities(
                effects=prog.effects, target_schema=bad_schema, mechanic_ids=prog.coverage,
            ),
            (),
        )

    def test_barbed_sextant_mana_and_delayed_upkeep_draw_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Barbed Sextant", 1)
        prog = programs[0]
        self.assertEqual(prog.provenance.get("template_id"), "fixed-effect-clause-sequence-v1")
        self.assertEqual([e["op"] for e in prog.effects], ["choose_mana", "delayed_trigger"])
        self.assertIn("mana.production.fixed_resolution", prog.capability_dependencies)
        self.assertIn("trigger.delayed.fixed_next_turn_draw", prog.capability_dependencies)
        self.assertIn("activation.source_zone_change.fixed", prog.capability_dependencies)

        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("next turn's upkeep", "next end step"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Fail-closed: non-mana unrelated first effect cannot piggyback delayed draw.
        self.assertEqual(
            fixed_effect_clause_sequence_node_capabilities(
                effects=({"op": "life", "player": "$controller", "delta": 1}, prog.effects[1]),
                target_schema=None,
                mechanic_ids=prog.coverage,
            ),
            (),
        )

    def test_unleash_shell_and_carnival_carnage_controller_damage_exact_and_strict(self) -> None:
        us_rec, _us_ir, us_progs = self._compile_and_bind_strict("Unleash Shell", 1)
        us = us_progs[0]
        self.assertEqual(us.provenance.get("template_id"), "bound-effect-program-v1")
        self.assertEqual([e["op"] for e in us.effects], ["damage", "damage"])
        self.assertEqual(us.effects[0]["amount"], 5)
        self.assertEqual(us.effects[1]["amount"], 2)
        self.assertEqual(us.effects[0]["target"], "$target.0")
        self.assertEqual(us.effects[1]["target"]["kind"], "target_controller_information")
        self.assertIn(TARGET_CONTROLLER_INFORMATION_CAPABILITY, us.capability_dependencies)

        _cc_rec, _cc_ir, cc_progs = self._compile_and_bind_strict("Carnival // Carnage", 2)
        carnival, carnage = cc_progs
        self.assertEqual([e["op"] for e in carnival.effects], ["damage", "damage"])
        self.assertEqual(carnival.effects[0]["amount"], 1)
        self.assertEqual(carnival.effects[1]["amount"], 1)
        self.assertEqual(carnival.effects[1]["target"]["kind"], "target_controller_information")
        self.assertEqual([e["op"] for e in carnage.effects], ["damage", "choose_cards_apnap"])

        # Negative compiler mutation: wrong referent must not lower through target_controller_information.
        mut = replace(us_rec, oracle_text=us_rec.oracle_text.replace("that permanent's controller", "that permanent's owner"))
        mut_ir = compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual(mut_ir.status, "exact")


if __name__ == "__main__":
    unittest.main()
