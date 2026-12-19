"""Focused compiler, guard, behavioral, multiplayer, and replay tests for Batch 3 Wave 2."""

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
from quorune.counter_placement import place_counters_on_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.zones_and_attachments import (
    _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice,
)
from quorune.errors import GameRuleError
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.conditional_destroy import (
    CONDITIONAL_DESTROY_CAPABILITIES,
    CONDITIONAL_DESTROY_FIELD,
    conditional_destroy_node_capabilities,
    conditional_destroy_target_schema,
    optional_destroy_tapped_creature_effect,
    validate_optional_destroy_tapped_creature,
)
from quorune.rules.fixed_controller_effect_shapes import (
    entry_counter_draw_runtime_dependencies,
    fixed_counter_controller_effect_sequence_node_capabilities,
)
from quorune.rules.query_counter_placement import (
    QUERY_COUNTER_CAPABILITIES,
    QUERY_COUNTER_FIELD,
    apply_query_counter_placement,
    query_counter_placement_effect,
    query_counter_placement_node_capabilities,
    validate_query_counter_placement,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w2.sqlite3"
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

    def test_all_three_cards_compile_exact_and_bind_strictly(self):
        for name in (
            "Chishiro, the Shattered Blade",
            "Deathbringer Liege",
            "Exsanguinator Cavalry",
        ):
            with self.subTest(card=name):
                self._assert_card_exact_and_closed(name)

    def test_chishiro_query_counter_guards_and_runtime(self):
        query = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(modified=True),
        )
        effect = query_counter_placement_effect(query, counter="+1/+1", amount=1, relation="controller")
        self.assertEqual(
            QUERY_COUNTER_CAPABILITIES,
            query_counter_placement_node_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=("cr-122-counters",),
            ),
        )
        self.assertEqual((), query_counter_placement_node_capabilities(
            effects=(effect,), target_schema={"zones": ["battlefield"]}, mechanic_ids=("cr-122-counters",),
        ))
        self.assertEqual((), query_counter_placement_node_capabilities(
            effects=(effect,), target_schema=None, mechanic_ids=(),
        ))
        for bad in (
            {**effect, "amount": 0},
            {**effect, "amount": True},
            {**effect, "relation": "bogus"},
            {**effect, QUERY_COUNTER_FIELD: True},
            {**effect, "extra": 1},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_query_counter_placement(bad)
        with self.assertRaises(GameRuleError):
            apply_query_counter_placement(SimpleNamespace(), effect, actor="A", operation="tap", reason="bad")

        game = self.session(7209911)
        engine = game.engine
        own_mod = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="MOD-A")
        own_plain = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="PLAIN-A")
        opp_mod = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="MOD-B")
        place_counters_on_refs(
            engine, actor="A", object_refs=(own_mod.ref, opp_mod.ref),
            counter_name="+1/+1", amount=1, reason="setup",
        )
        placed = apply_query_counter_placement(
            engine, effect, actor="A", operation="counter_all_subtype", reason="Chishiro",
        )
        self.assertEqual([own_mod.ref], placed)
        self.assertEqual(2, own_mod.counters.get("+1/+1", 0))
        self.assertEqual(0, own_plain.counters.get("+1/+1", 0))
        self.assertEqual(1, opp_mod.counters.get("+1/+1", 0))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_deathbringer_liege_conditional_destroy_guards_and_runtime(self):
        effect = optional_destroy_tapped_creature_effect()
        validate_optional_destroy_tapped_creature(effect)
        self.assertEqual(
            CONDITIONAL_DESTROY_CAPABILITIES,
            conditional_destroy_node_capabilities(
                effects=(effect,), target_schema=conditional_destroy_target_schema(),
                mechanic_ids=("fixed-optional-effect-choice", "destroy", "cr-115-targets"),
            ),
        )
        self.assertEqual((), conditional_destroy_node_capabilities(
            effects=(effect,), target_schema=None,
            mechanic_ids=("fixed-optional-effect-choice", "destroy", "cr-115-targets"),
        ))
        for bad in (
            {**effect, "player": "A"},
            {**effect, "effects": [{**effect["effects"][0], CONDITIONAL_DESTROY_FIELD: True}]},
            {**effect, "effects": [{**effect["effects"][0], "card": "$source"}]},
            {**effect, "effects": [{**effect["effects"][0], "target_condition": {"queries_any": []}}]},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_optional_destroy_tapped_creature(bad)

        game = self.session(7209922)
        engine = game.engine
        tapped_opp = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="TAPPED-B")
        untapped_opp = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="UNTAPPED-B")
        tapped_opp.tapped = True
        cond = effect["effects"][0]["target_condition"]

        # Untapped target => clean no-op, survives on battlefield.
        res_untapped = _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice(
            engine,
            {"op": "destroy", "card": untapped_opp.ref, "target_condition": cond},
            actor="A", operation="destroy", reason="Deathbringer Liege",
        )
        self.assertIsNone(res_untapped)
        self.assertEqual("battlefield", untapped_opp.zone)

        # Tapped target => destroyed to graveyard.
        res_tapped = _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice(
            engine,
            {"op": "destroy", "card": tapped_opp.ref, "target_condition": cond},
            actor="A", operation="destroy", reason="Deathbringer Liege",
        )
        self.assertIsNotNone(res_tapped)
        self.assertEqual("graveyard", tapped_opp.zone)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_exsanguinator_cavalry_runtime_dependency_guards(self):
        ir = self._assert_card_exact_and_closed("Exsanguinator Cavalry")
        node = ir.faces[0].nodes[1]
        self.assertEqual("damage.dealt", node.event)
        self.assertEqual(2, len(node.effects))
        self.assertEqual("$event.counter_object", node.effects[0]["card"])
        self.assertEqual("create_token", node.effects[1]["op"])
        self.assertEqual("Blood Token", node.effects[1]["name"])

        bad_token = {**node.effects[1], "name": "Treasure Token"}
        self.assertEqual(
            (),
            fixed_counter_controller_effect_sequence_node_capabilities(
                effects=(node.effects[0], bad_token),
                target_schema=None,
                mechanic_ids=node.mechanics,
            ),
        )
        with self.assertRaises(ValueError):
            entry_counter_draw_runtime_dependencies(SimpleNamespace(
                event="creature.enter", active_zone="battlefield",
                event_condition=None, cost_schema=None, handlers=(),
                effects=node.effects, target_schema=None, coverage=node.mechanics,
            ))
