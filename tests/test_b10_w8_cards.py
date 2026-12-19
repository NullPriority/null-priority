"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 8 (Defensive Maneuvers + Witch's Vengeance)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.resolution_characteristic_model import (
    CHOSEN_CREATURE_TYPE_MODIFIER_FIELD,
    ChosenCreatureTypeModifier,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
WAVE8_CARDS = ("Defensive Maneuvers", "Witch's Vengeance")


class Batch10Wave8Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w8.sqlite3"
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

    def test_wave8_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE8_CARDS:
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

    def test_chosen_type_modifier_v1_preserved_and_v2_guards_fail_closed(self):
        v1 = ChosenCreatureTypeModifier(2, True)
        self.assertEqual(1, v1.choice_effect()[CHOSEN_CREATURE_TYPE_MODIFIER_FIELD]["schema_version"])
        self.assertEqual(v1, ChosenCreatureTypeModifier.from_effect(v1.choice_effect()))

        v2_def = ChosenCreatureTypeModifier(0, False, toughness=4)
        self.assertEqual(2, v2_def.choice_effect()[CHOSEN_CREATURE_TYPE_MODIFIER_FIELD]["schema_version"])
        self.assertEqual(v2_def, ChosenCreatureTypeModifier.from_effect(v2_def.choice_effect()))

        v2_neg = ChosenCreatureTypeModifier(-3, False, toughness=-3)
        self.assertEqual(v2_neg, ChosenCreatureTypeModifier.from_effect(v2_neg.choice_effect()))

        for bad in (
            {"amount": 0, "trample": False, "toughness": 0},
            {"amount": 100, "trample": False, "toughness": 0},
            {"amount": 0, "trample": False, "toughness": -100},
            {"amount": True, "trample": False, "toughness": 4},
            {"amount": 0, "trample": "no", "toughness": 4},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ChosenCreatureTypeModifier(**bad)

        with self.assertRaises(ValueError):
            ChosenCreatureTypeModifier.from_effect({
                "op": "choose_creature_type",
                CHOSEN_CREATURE_TYPE_MODIFIER_FIELD: {"schema_version": 2, "amount": 0, "trample": False},
            })
        with self.assertRaises(ValueError):
            ChosenCreatureTypeModifier.from_effect({
                "op": "choose_creature_type",
                CHOSEN_CREATURE_TYPE_MODIFIER_FIELD: {
                    "schema_version": 2, "amount": 0, "toughness": 4, "trample": False, "extra": 1,
                },
            })
        with self.assertRaises(ValueError):
            v2_def.modifier_effect("notacreaturesubtype")

    def test_defensive_maneuvers_and_witchs_vengeance_modifier_effects_and_replay(self):
        game = self.session(20261081)
        engine = game.engine
        eff_def = ChosenCreatureTypeModifier(0, False, toughness=4).modifier_effect("soldier")
        self.assertEqual("modify_all_matching_permanents_until_end_of_turn", eff_def["op"])
        self.assertEqual((0, 4), (eff_def["power"], eff_def["toughness"]))
        self.assertEqual(("soldier",), tuple(eff_def["predicate"]["subtypes_all"]))

        eff_neg = ChosenCreatureTypeModifier(-3, False, toughness=-3).modifier_effect("goblin")
        self.assertEqual((-3, -3), (eff_neg["power"], eff_neg["toughness"]))
        self.assertEqual(("goblin",), tuple(eff_neg["predicate"]["subtypes_all"]))

        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
