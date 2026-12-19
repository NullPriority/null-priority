"""Focused compiler, guard, behavioral, and replay tests for the 5-card Oni subtype-absence cluster (fam_trigger_effect Wave 3)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
ONI_CARDS = (
    "Scourge of Numai",
    "Raving Oni-Slave",
    "Painwracker Oni",
    "Gutwrencher Oni",
    "Takenuma Bleeder",
)


class FamTriggerEffectWave3OniAbsenceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te3-oni-absence.sqlite3"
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

    def test_fam_te3_oni_absence_cards_compile_exact_and_bind_strictly(self):
        for name in ONI_CARDS:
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

    def test_fam_te3_oni_absence_condition_guards_fail_closed(self):
        ogre = fixed_public_state_condition("you don't control an Ogre", source_name="Scourge of Numai")
        self.assertIsNotNone(ogre)
        self.assertIs(FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST, ogre.kind)
        self.assertEqual(0, ogre.amount)
        self.assertEqual(("ogre",), ogre.quantity.query.subtypes_all)

        demon = fixed_public_state_condition("you don’t control a Demon", source_name="Raving Oni-Slave")
        self.assertIsNotNone(demon)
        self.assertEqual(("demon",), demon.quantity.query.subtypes_all)

        # Out-of-scope negated shapes must remain rejected.
        for bad in (
            "you don't control another Ogre",
            "you don't control a creature with flying",
            "you don't control two Ogres",
        ):
            with self.subTest(condition=bad):
                self.assertIsNone(fixed_public_state_condition(bad, source_name="Scourge of Numai"))

    def test_fam_te3_oni_absence_applies_life_loss_and_replays(self):
        record = self.pinned_db.lookup("Scourge of Numai", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        node = next(n for n in ir.faces[0].nodes if n.event == "step.begin")
        effect = dict(node.effects[0])
        self.assertEqual("apply_if_public_condition", effect["op"])
        self.assertEqual("query_count_at_most", effect["condition"]["kind"])
        self.assertEqual(0, effect["condition"]["amount"])
        self.assertEqual(["ogre"], effect["condition"]["quantity"]["query"]["subtypes_all"])

        game = self.session(20261571)
        engine = game.engine
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="NO-OGRE")
        cond = FixedPublicStateConditionSpec.from_dict(effect["condition"])
        self.assertTrue(engine._fixed_public_state_condition_holds(src, cond))
        before = engine.state.players["A"].life
        engine.apply_effect({**effect["effects"][0], "player": "A"}, actor="A")
        self.assertEqual(before - 2, engine.state.players["A"].life)
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
