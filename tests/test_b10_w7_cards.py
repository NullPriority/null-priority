"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 7 (Ashenmoor Liege)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.stack_controller_life_loss import (
    DEPENDENCIES as LOSS_DEPS,
    node_capabilities as stack_loss_node_capabilities,
    program_dependencies as stack_loss_program_dependencies,
    stack_controller_life_loss_effect,
)
from quorune.rules.target_announcements import TARGET_ANNOUNCEMENT_EVENT
from quorune.semantics import SemanticRegistry
from quorune.trigger_discovery import semantic_event_condition_matches
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch10Wave7Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w7.sqlite3"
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

    def test_ashenmoor_liege_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Ashenmoor Liege", fuzzy=False)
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

    def test_stack_controller_life_loss_guards_fail_closed(self):
        eff = stack_controller_life_loss_effect(4)
        self.assertEqual({"op": "lose_life", "player": "$context.stack_controller", "amount": 4}, eff)
        self.assertEqual(LOSS_DEPS, stack_loss_node_capabilities((eff,), None, ("cr-119-life",)))
        self.assertEqual((), stack_loss_node_capabilities((eff,), {"zones": ["player"], "count": 1}, ("cr-119-life",)))
        for bad in (0, -1, 11, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                stack_controller_life_loss_effect(bad)

        good_condition = {"all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "stack_controller", "op": "ne", "value": "$source.controller"},
        ]}
        valid_program = SimpleNamespace(
            effects=(eff,),
            target_schema=None,
            coverage=("cr-119-life",),
            event=TARGET_ANNOUNCEMENT_EVENT,
            active_zone="battlefield",
            cost_schema=None,
            handlers=(),
            trigger_limit=None,
            event_condition=good_condition,
        )
        self.assertEqual(LOSS_DEPS, stack_loss_program_dependencies(valid_program))
        for bad_prog in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            {"trigger_limit": {"kind": "once_each_turn"}},
        ):
            with self.subTest(bad_prog=bad_prog), self.assertRaises(ValueError):
                stack_loss_program_dependencies(SimpleNamespace(**{**valid_program.__dict__, **bad_prog}))

    def test_ashenmoor_liege_opponent_vs_self_targeting_and_replay(self):
        game = self.session(20261071)
        engine = game.engine
        liege = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="LIEGE")
        cond = {"all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "stack_controller", "op": "ne", "value": "$source.controller"},
        ]}
        # Opponent B targeting Liege: MUST match
        self.assertTrue(semantic_event_condition_matches(
            engine, cond, source=liege, context={"card": "LIEGE", "stack_controller": "B"},
        ))
        # Controller A targeting own Liege: MUST NOT match
        self.assertFalse(semantic_event_condition_matches(
            engine, cond, source=liege, context={"card": "LIEGE", "stack_controller": "A"},
        ))
        # Opponent B targeting another creature: MUST NOT match
        self.assertFalse(semantic_event_condition_matches(
            engine, cond, source=liege, context={"card": "OTHER", "stack_controller": "B"},
        ))
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
