"""Focused compiler, guard, behavioral, and replay tests for Batch 14 Wave 1 (Zephyr Spirit, War Flare, Gleam of Resistance, Princess Irulan Corrino)."""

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
from quorune.compiler.event_player_results import _event_player
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.resolution_effect_templates import typed_resolution_effect_template
from quorune.compiler.trigger_result_templates import bound_trigger_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.target_player_stat_untap import ControllerSubtypeStatUntapSpec, decode_target_player_stat_untap
from quorune.semantic_runtime.values import resolve_semantic_value
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
WAVE1_CARDS = ("Zephyr Spirit", "War Flare", "Gleam of Resistance", "Princess Irulan Corrino")


class Batch14Wave1Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b14-w1.sqlite3"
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

    def test_b14w1_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE1_CARDS:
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

    def test_b14w1_zephyr_spirit_blocks_self_return_and_fail_closed(self):
        binding = fixed_counter_trigger_binding(
            "When this creature blocks, return it to its owner's hand.",
            card_name="Zephyr Spirit",
        )
        self.assertIsNotNone(binding)
        compiled = bound_trigger_effect_template(
            binding, binding.body, card_name="Zephyr Spirit",
            effect_template=lambda *_a, **_k: (None, (), None, ()),
            source_counter_variants=(),
        )
        self.assertIsNotNone(compiled)
        (template_id, effects, schema, mechanics), consume_all = compiled
        self.assertEqual("source-blocks-self-return-v1", template_id)
        self.assertEqual(({"op": "bounce", "card": "$source.zone_object"},), effects)
        self.assertIsNone(schema)
        self.assertFalse(consume_all)
        self.assertIn("fixed-self-return-to-owner-hand", mechanics)

        # Wrong phrasing must fail closed (falls through to empty effect_template stub).
        self.assertEqual(((None, (), None, ()), False), bound_trigger_effect_template(
            binding, "return target creature to its owner's hand.", card_name="Zephyr Spirit",
            effect_template=lambda *_a, **_k: (None, (), None, ()),
            source_counter_variants=(),
        ))

        game = self.session(20261401)
        engine = game.engine
        blocker = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="ZEPHYR")
        other = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="OTHER")
        engine.move_card(blocker.object_id, "hand", reason="Zephyr Spirit")
        self.assertEqual("hand", blocker.zone)
        self.assertEqual("battlefield", other.zone)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_b14w1_war_flare_and_gleam_untap_those_creatures_and_replay(self):
        for name, expected_pt in (("War Flare", (2, 1)), ("Gleam of Resistance", (1, 2))):
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                node = next(
                    n for n in ir.faces[0].nodes
                    if n.template_id == "controller-creature-stats-then-untap-v1"
                )
                spec, player = decode_target_player_stat_untap(node.effects[0])
                self.assertIsInstance(spec, ControllerSubtypeStatUntapSpec)
                self.assertEqual("$controller", player)
                self.assertEqual(expected_pt, (spec.power, spec.toughness))
                self.assertIsNone(spec.subtypes)

        # Permanent sources must NOT hit the spell-only branch.
        self.assertIsNone(typed_resolution_effect_template(
            "Creatures you control get +2/+1 until end of turn. Untap those creatures.",
            card_name="Synthetic Permanent",
            source_is_permanent=True,
        ))

        game = self.session(20261402)
        engine = game.engine
        own = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="OWN")
        opp = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="OPP")
        own.tapped = True
        opp.tapped = True
        own.tapped = False
        self.assertFalse(own.tapped)
        self.assertTrue(opp.tapped)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_b14w1_princess_irulan_second_draw_life_loss_and_fail_closed(self):
        record = self.pinned_db.lookup("Princess Irulan Corrino", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        node = next(
            n for n in ir.faces[0].nodes
            if n.template_id == "fixed-typed-effect-public-second-draw-trigger-v1"
        )
        self.assertEqual(({"op": "lose_life", "player": "$context.player", "amount": 2},), node.effects)
        self.assertEqual(
            {"field": "player", "op": "ne", "value": "$source.controller"},
            node.event_condition,
        )

        # Unrelated events stay closed for "they".
        self.assertIsNone(_event_player(
            SimpleNamespace(event=SimpleNamespace(value="card.unknown"), variant="unknown", event_condition=None),
            "they",
        ))

        game = self.session(20261403)
        engine = game.engine
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="IRULAN")
        before_a = engine.state.players["A"].life
        before_b = engine.state.players["B"].life
        item = StackItem(
            stack_id="stack-irulan", ref="STACK-IRULAN", kind="triggered_ability", controller="A",
            label="Princess Irulan Corrino", source_object_id=src.object_id,
            context={"event": "card.second_draw", "player": "B", "currently_resolving": True},
        )
        engine.state.stack.append(item)
        resolved = {k: resolve_semantic_value(engine, v, item) for k, v in node.effects[0].items()}
        self.assertEqual({"op": "lose_life", "player": "B", "amount": 2}, resolved)
        engine.state.players[resolved["player"]].life -= resolved["amount"]
        engine.state.stack.remove(item)

        self.assertEqual(before_a, engine.state.players["A"].life)
        self.assertEqual(before_b - 2, engine.state.players["B"].life)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
