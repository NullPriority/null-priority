"""Focused compiler, guard, behavioral, multiplayer, and replay tests for Batch 3 Wave 3."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.trigger_discovery import semantic_event_condition_matches
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave3Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w3.sqlite3"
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

    def _assert_card_exact_and_closed(self, name: str):
        record = self.pinned_db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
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
        return ir

    def test_both_cards_compile_exact_and_bind_strictly(self):
        for name in ("Canoptek Tomb Sentinel", "Deathleaper, Terror Weapon"):
            with self.subTest(card=name):
                self._assert_card_exact_and_closed(name)

    def test_canoptek_tomb_sentinel_graveyard_entry_condition_and_guards(self):
        ir = self._assert_card_exact_and_closed("Canoptek Tomb Sentinel")
        exile_node = ir.faces[0].nodes[1]
        self.assertEqual("permanent.enter.self", exile_node.event)
        self.assertEqual({"field": "from", "op": "eq", "value": "graveyard"}, exile_node.event_condition)
        self.assertEqual("exile_permanent_targets", exile_node.effects[0]["op"])
        self.assertIn("trigger.event.normalized_zone_change", exile_node.capability_dependencies)
        self.assertIn("target.revalidate_resolution", exile_node.capability_dependencies)

        # Positive: entered from graveyard matches; negative: entered from hand/library/stack/exile does NOT.
        game = self.session(7309911)
        engine = game.engine
        sentinel = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="SENTINEL-1")
        self.assertTrue(semantic_event_condition_matches(
            engine, exile_node.event_condition, source=sentinel, context={"from": "graveyard"},
        ))
        for origin in ("hand", "library", "stack", "exile", "command"):
            with self.subTest(origin=origin):
                self.assertFalse(semantic_event_condition_matches(
                    engine, exile_node.event_condition, source=sentinel, context={"from": origin},
                ))
        self.assertIsNone(fixed_public_event_binding_spec(
            "When this creature enters from exile, draw a card.", card_name="Test",
        ))
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_deathleaper_entered_this_turn_double_strike_contract_and_query(self):
        ir = self._assert_card_exact_and_closed("Deathleaper, Terror Weapon")
        static_node = ir.faces[0].nodes[2]
        self.assertEqual("static_ability", static_node.kind)
        self.assertEqual("characteristics.evaluate", static_node.event)
        handler = static_node.handlers[0]
        self.assertEqual("continuous.ability.fixed-query-keyword-grant.v1", handler["handler_id"])
        self.assertEqual(["Double Strike"], handler["modifier"]["add_abilities"])
        query = ObjectQuerySpec.from_dict(handler["condition"]["predicate"])
        self.assertEqual(PermanentStatePredicateSpec(entered_this_turn=True), query.state_predicate)
        self.assertIn("combat.damage.participation.strike_steps", static_node.capability_dependencies)
        self.assertIn("continuous.ability.fixed_query_keyword_grant", static_node.capability_dependencies)
        self.assertIn("state_query.permanent.public_state_predicate", static_node.capability_dependencies)

        game = self.session(7309922)
        engine = game.engine
        fresh = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="FRESH-A")
        old = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="OLD-A")
        opp_fresh = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="FRESH-B")
        turn_seq = max(1, engine.state.turn_sequence)
        engine.state.turn_sequence = turn_seq
        fresh.entered_battlefield_turn_sequence = turn_seq
        opp_fresh.entered_battlefield_turn_sequence = turn_seq
        old.entered_battlefield_turn_sequence = turn_seq - 1

        from dataclasses import replace
        from quorune.continuous_effect_state import matching_battlefield_objects
        matched = {c.ref for c in matching_battlefield_objects(engine, replace(query, controller="A"))}
        self.assertEqual({fresh.ref}, matched)
        self.assertNotIn(old.ref, matched)
        self.assertNotIn(opp_fresh.ref, matched)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )
