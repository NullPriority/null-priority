"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 6 (Avacyn's Collar + Slayer's Plate)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.trigger_discovery import semantic_event_condition_matches
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
WAVE6_CARDS = ("Avacyn's Collar", "Slayer's Plate")


class Batch10Wave6Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w6.sqlite3"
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

    def test_wave6_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE6_CARDS:
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                self.assertEqual((), ir.material_residuals, name)
                program = compile_best_available_card_program(
                    self.pinned_db, record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
                self.assertEqual([], program.trust_closure.get("blockers"), name)
                bound = bind_card_program_runtime(
                    program, capability_registry=self.registry, profile="commander_review",
                )
                self.assertEqual([], bound.get("blockers"), name)

    def test_attached_death_subtype_binding_and_guards_fail_closed(self):
        binding = fixed_counter_trigger_binding(
            "Whenever equipped creature dies, if it was a Human, create a 1/1 white Spirit creature token with flying.",
            card_name="Avacyn's Collar",
        )
        self.assertIsNotNone(binding)
        self.assertEqual("creature.dies", binding.event.value)
        self.assertEqual("equipped_creature_dies", binding.variant)
        self.assertEqual(
            {"all": [
                {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                {"field": "subtypes", "op": "contains_any", "value": ["human"]},
            ]},
            binding.public_condition,
        )
        self.assertIsNone(
            fixed_counter_trigger_binding(
                "Whenever equipped creature dies, if it was a NotARealSubtype, create a 1/1 white Spirit creature token with flying.",
                card_name="Avacyn's Collar",
            )
        )
        self.assertIsNone(
            fixed_counter_trigger_binding(
                "Whenever a creature dies, if it was a Human, create a 1/1 white Spirit creature token with flying.",
                card_name="Avacyn's Collar",
            )
        )

    def test_attached_death_subtype_condition_matches_and_replay(self):
        game = self.session(20261061)
        engine = game.engine
        collar = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="COLLAR")
        binding = fixed_counter_trigger_binding(
            "Whenever equipped creature dies, if it was a Human, create a 1/1 white Spirit creature token with flying.",
            card_name="Avacyn's Collar",
        )
        cond = binding.public_condition

        # Equipped Human dying: MUST match
        self.assertTrue(semantic_event_condition_matches(
            engine, cond, source=collar, context={"attachments": ["COLLAR"], "subtypes": ["human", "cleric"]},
        ))
        # Equipped non-Human dying: MUST NOT match
        self.assertFalse(semantic_event_condition_matches(
            engine, cond, source=collar, context={"attachments": ["COLLAR"], "subtypes": ["zombie"]},
        ))
        # Unequipped Human dying: MUST NOT match
        self.assertFalse(semantic_event_condition_matches(
            engine, cond, source=collar, context={"attachments": ["OTHER"], "subtypes": ["human"]},
        ))
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
