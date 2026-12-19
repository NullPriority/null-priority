"""Focused compiler, guard, behavioral, and replay tests for Batch 3 Wave 4 (Defy Death)."""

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
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.reanimation_subtype_counters import (
    DEPENDENCIES,
    FIELD,
    OWN_CREATURE_TARGET,
    apply_reanimation_subtype_counters,
    reanimation_subtype_counters_effect,
    reanimation_subtype_counters_node_capabilities,
    validate_reanimation_subtype_counters,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave4Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w4.sqlite3"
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

    def test_defy_death_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Defy Death", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("resolve", node.event)
        self.assertEqual((reanimation_subtype_counters_effect("angel", 2),), node.effects)
        self.assertEqual(OWN_CREATURE_TARGET, node.target_schema)
        for cap in DEPENDENCIES:
            self.assertIn(cap, node.capability_dependencies)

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

    def test_defy_death_guards_reject_malformed_descriptors(self):
        effect = reanimation_subtype_counters_effect("angel", 2)
        self.assertEqual(("angel", "+1/+1", 2), validate_reanimation_subtype_counters(effect))
        self.assertEqual(
            DEPENDENCIES,
            reanimation_subtype_counters_node_capabilities((effect,), OWN_CREATURE_TARGET),
        )
        self.assertEqual((), reanimation_subtype_counters_node_capabilities((effect,), None))
        for bad in (
            {**effect, "tapped": True},
            {**effect, "card": "$source"},
            {**effect, "controller": "A"},
            {**effect, FIELD: {"schema_version": 2, "subtype": "angel", "counter": "+1/+1", "amount": 2}},
            {**effect, FIELD: {"schema_version": 1, "subtype": "not_a_type", "counter": "+1/+1", "amount": 2}},
            {**effect, FIELD: {"schema_version": 1, "subtype": "angel", "counter": "+1/+1", "amount": 0}},
            {**effect, FIELD: {"schema_version": 1, "subtype": "angel", "counter": "charge", "amount": 2}},
            {**effect, "extra": 1},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_reanimation_subtype_counters(bad)

        with self.assertRaises(GameRuleError):
            apply_reanimation_subtype_counters(None, effect, actor="A", reason="unbound")

    def test_defy_death_runtime_angel_gets_counters_nonangel_does_not_and_replays(self):
        game = self.session(7409911)
        engine = game.engine
        bear = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-BEAR")
        human = self.add(engine, "Generic Bound Body", seat="A", zone="graveyard", ref="GY-HUMAN")

        moved_plain = apply_reanimation_subtype_counters(
            engine,
            reanimation_subtype_counters_effect("human", 2, card=bear.ref, controller="A"),
            actor="A",
            reason="Defy Death",
        )
        self.assertEqual("battlefield", moved_plain.zone)
        self.assertEqual(0, moved_plain.counters.get("+1/+1", 0))

        moved_human = apply_reanimation_subtype_counters(
            engine,
            reanimation_subtype_counters_effect("human", 2, card=human.ref, controller="A"),
            actor="A",
            reason="Defy Death",
        )
        self.assertEqual("battlefield", moved_human.zone)
        self.assertEqual(2, moved_human.counters.get("+1/+1", 0))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )
