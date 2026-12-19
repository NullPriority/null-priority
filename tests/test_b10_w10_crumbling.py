"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 10b (Crumbling Colossus + Keldon Battlewagon trigger)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.delayed_object_templates import delayed_object_result
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch10Wave10CrumblingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w10-crumbling.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_b10w10_crumbling_colossus_compiles_exact_and_keldon_trigger_closes(self):
        record = self.pinned_db.lookup("Crumbling Colossus", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

        keldon = self.pinned_db.lookup("Keldon Battlewagon", fuzzy=False)
        keldon_ir = compile_oracle_card(
            keldon, capability_registry=self.registry, capability_profile="commander_review",
        )
        attack_node = next(
            n for n in keldon_ir.faces[0].nodes
            if n.template_id == "fixed-typed-effect-source-attacks-trigger-v1"
        )
        self.assertTrue(attack_node.exact)
        self.assertEqual(
            {
                "op": "schedule_fixed_object_action",
                "schema_version": 1,
                "object": "$source.zone_object",
                "action": "sacrifice",
                "timing": "end_of_combat",
            },
            dict(attack_node.effects[0]),
        )

    def test_b10w10_when_this_creature_attacks_binding_matches_whenever_and_replays(self):
        when_binding = fixed_counter_trigger_binding(
            "When this creature attacks, sacrifice it at end of combat.",
            card_name="Crumbling Colossus",
        )
        whenever_binding = fixed_counter_trigger_binding(
            "Whenever this creature attacks, sacrifice it at end of combat.",
            card_name="Crumbling Colossus",
        )
        self.assertIsNotNone(when_binding)
        self.assertIsNotNone(whenever_binding)
        self.assertEqual(whenever_binding.event, when_binding.event)
        self.assertEqual(whenever_binding.variant, when_binding.variant)
        self.assertEqual(
            delayed_object_result(whenever_binding, whenever_binding.body, card_name="Crumbling Colossus"),
            delayed_object_result(when_binding, when_binding.body, card_name="Crumbling Colossus"),
        )
        # Non-matching phrasing must remain None.
        self.assertIsNone(fixed_counter_trigger_binding(
            "When another creature attacks, sacrifice it at end of combat.",
            card_name="Crumbling Colossus",
        ))

        game = self.session(20261102)
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
