"""Focused compiler, guard, behavioral, and replay tests for Scorch Spitter (fam_trigger_effect Wave 3)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import declared_attacks_damage
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave3ScorchSpitterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te3-scorch-spitter.sqlite3"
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

    def test_fam_te3_scorch_spitter_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Scorch Spitter", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "creature.attacks")
        self.assertEqual((declared_attacks_damage.instruction(3),), node.effects)
        self.assertEqual(declared_attacks_damage.condition(3), node.event_condition)
        self.assertIn("damage.result.planeswalker_loyalty", node.capability_dependencies)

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

    def test_fam_te3_scorch_spitter_program_dependencies_fail_closed(self):
        good = SimpleNamespace(
            effects=(declared_attacks_damage.instruction(3),),
            handlers=(),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            coverage=("cr-120-damage", CURRENT_ABILITY_FRAGMENT_COVERAGE),
            event="creature.attacks",
            active_zone="battlefield",
            event_condition=declared_attacks_damage.condition(3),
        )
        deps = declared_attacks_damage.program_dependencies(good)
        self.assertIn("damage.result.planeswalker_loyalty", deps)

        # Wrong event must fail closed.
        with self.assertRaises(ValueError):
            declared_attacks_damage.program_dependencies(SimpleNamespace(
                **{**good.__dict__, "event": "creature.becomes_blocked"},
            ))
        # Mismatched event condition (v2 condition with v3 instruction) must fail closed.
        with self.assertRaises(ValueError):
            declared_attacks_damage.program_dependencies(SimpleNamespace(
                **{**good.__dict__, "event_condition": declared_attacks_damage.condition(2)},
            ))

    def test_fam_te3_scorch_spitter_deals_1_damage_and_replays(self):
        game = self.session(20261591)
        engine = game.engine
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="SPIT")
        before = engine.state.players["B"].life
        engine.apply_effect(
            {"op": "damage", "source": src.ref, "target": "B", "amount": 1},
            actor="A",
        )
        self.assertEqual(before - 1, engine.state.players["B"].life)
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
