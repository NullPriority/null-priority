"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 6 (Avacyn's Collar + Slayer's Plate)."""

from __future__ import annotations

import unittest

from compiler_contract_fixture import assert_pinned_card_program_closed
from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import setup_bound_effect_program_cls
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.trigger_discovery import semantic_event_condition_matches
from quorune.semantics import SemanticRegistry
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
WAVE6_CARDS = ("Avacyn's Collar", "Slayer's Plate")


class Batch10Wave6Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_effect_program_cls(cls, "b10-w6.sqlite3", PINNED_DB)

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def test_wave6_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE6_CARDS:
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                assert_pinned_card_program_closed(
                    self, record, name,
                    lambda: compile_oracle_card, lambda: compile_best_available_card_program,
                    lambda: SemanticRegistry, lambda: bind_card_program_runtime,
                )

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
