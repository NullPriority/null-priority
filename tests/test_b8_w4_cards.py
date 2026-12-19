"""Focused tests for Batch 8 Wave 4 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.graveyard_exile_token_templates import graveyard_exile_token_template
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_exile_branches import graveyard_exile_branch_target_schema
from quorune.rules.graveyard_exile_tokens import graveyard_exile_token_node_capabilities

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch8Wave4CardTests(unittest.TestCase):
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

    def test_b8_w4_ethereal_absolution_opponent_graveyard_token(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Ethereal Absolution", 3)
        exile_prog = programs[2]
        self.assertEqual(
            exile_prog.provenance.get("template_id"),
            "graveyard-exile-fixed-creature-token-v1",
        )
        self.assertEqual(
            exile_prog.target_schema,
            {
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "opponent",
                "count": 1,
            },
        )
        self.assertIn("card.exile.public_graveyard", exile_prog.capability_dependencies)
        self.assertIn("card.exile.public_graveyard_fixed_creature_token", exile_prog.capability_dependencies)
        self.assertIn("token.creation.fixed_definition", exile_prog.capability_dependencies)

        # Fail-closed: unsupported owner relations must be rejected by both target schema helper and shape gate.
        with self.assertRaises(ValueError):
            graveyard_exile_branch_target_schema(owner_relation="controller")
        bad_schema = {**exile_prog.target_schema, "owner_relation": "controller"}
        self.assertEqual(
            graveyard_exile_token_node_capabilities(
                effects=exile_prog.effects,
                target_schema=bad_schema,
                mechanic_ids=exile_prog.coverage,
            ),
            (),
        )
        self.assertIsNone(
            graveyard_exile_token_template(
                "Exile target card from your graveyard. If it was a creature card, "
                "you create a 1/1 white and black Spirit creature token with flying."
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("an opponent's graveyard", "your graveyard"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b8_w4_crossbones_malicious_mercenary_bonus_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Crossbones, Malicious Mercenary", 2)
        trig = programs[1]
        self.assertEqual(
            trig.provenance.get("template_id"),
            "fixed-counter-subtype-entry-trigger-v1",
        )
        self.assertEqual([e["op"] for e in trig.effects], ["place_counters", "damage_each_opponent"])
        self.assertEqual(trig.effects[0]["amount"], 1)
        self.assertEqual(trig.effects[1]["amount"], 2)

        # Negative compiler mutation: mismatched subject breaks pronoun back-reference normalization.
        mut = replace(record, oracle_text=record.oracle_text.replace("on Crossbones.", "on Other Villain."))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
