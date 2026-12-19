"""Focused compiler, guard, behavioral, and replay tests for Batch 14 Wave 2 (Bereavement + Alaborn Zealot)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune import destruction
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.affected_player_discard_templates import defending_player_discard_result
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.affected_player_discard_capability_shapes import (
    fixed_context_player_discard_node_capabilities,
    is_closed_fixed_bound_discard_program,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.occurrence_object_results import block_counterpart_zone_capabilities
from quorune.semantic_runtime.values import resolve_semantic_value
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
WAVE2_CARDS = ("Bereavement", "Alaborn Zealot")


class Batch14Wave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b14-w2.sqlite3"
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

    def test_b14w2_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE2_CARDS:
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

    def test_b14w2_bereavement_previous_controller_discard_guards_and_replay(self):
        record = self.pinned_db.lookup("Bereavement", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node = ir.faces[0].nodes[0]
        effect = node.effects[0]
        self.assertEqual(["$context.previous_controller"], effect["players"])
        self.assertEqual(1, effect["count"])
        self.assertTrue(effect["hidden"])

        # Non-creature.dies events must reject $context.previous_controller.
        bad_prog = SimpleNamespace(
            effects=node.effects,
            target_schema=None,
            coverage=node.mechanics,
            capability_dependencies=node.capability_dependencies,
            event="step.begin",
            event_condition={"field": "step", "op": "eq", "value": "upkeep"},
        )
        self.assertFalse(is_closed_fixed_bound_discard_program(bad_prog))
        # Valid creature.dies program passes.
        good_prog = SimpleNamespace(**{**bad_prog.__dict__, "event": "creature.dies", "event_condition": node.event_condition})
        self.assertTrue(is_closed_fixed_bound_discard_program(good_prog))
        # defending_player_discard_result must reject "its controller" when not creature.dies.
        self.assertIsNone(defending_player_discard_result(
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), variant="your upkeep", event_condition=None),
            "its controller discards a card.",
        ))
        self.assertTrue(bool(fixed_context_player_discard_node_capabilities(
            effects=node.effects, target_schema=None, mechanic_ids=node.mechanics,
        )))

        game = self.session(20261421)
        engine = game.engine
        h1 = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="H1")
        h2 = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="H2")
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="BER")
        item = StackItem(
            stack_id="stack-ber", ref="STACK-BER", kind="triggered_ability", controller="A",
            label="Bereavement", source_object_id=src.object_id,
            context={"event": "creature.dies", "previous_controller": "B", "currently_resolving": True},
        )
        engine.state.stack.append(item)
        resolved = {k: resolve_semantic_value(engine, v, item) for k, v in effect.items()}
        self.assertEqual(["B"], resolved["players"])
        engine._issue_apnap_choice(
            effect=resolved,
            continuation={
                "stack_ref": item.ref,
                "effects": [],
                "destination": "graveyard",
                "note": "Bereavement",
                "semantic_frame": engine._semantic_frame(item, instruction_pointer=0),
            },
        )
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual(["B"], decision.actors)
        self.assertEqual(1, decision.payload_by_actor["B"]["count"])
        result = game.act("pilot:B", {"action_id": "choose", "cards": [h1.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", h1.zone)
        self.assertEqual("hand", h2.zone)
        engine.state.stack = [s for s in engine.state.stack if s.ref != item.ref]

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_b14w2_alaborn_zealot_destroy_both_guards_and_replay(self):
        record = self.pinned_db.lookup("Alaborn Zealot", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node = ir.faces[0].nodes[0]
        self.assertEqual(
            (
                {"op": "destroy", "card": "$source.zone_object"},
                {"op": "destroy", "card": "$event.block_counterpart"},
            ),
            node.effects,
        )
        # Missing destroy mechanic or extra targets must fail closed.
        self.assertEqual((), block_counterpart_zone_capabilities(
            effects=node.effects, target_schema=None, mechanic_ids=(),
        ))
        self.assertEqual((), block_counterpart_zone_capabilities(
            effects=node.effects, target_schema={"count": 1}, mechanic_ids=("destroy",),
        ))
        self.assertEqual((), block_counterpart_zone_capabilities(
            effects=tuple(reversed(node.effects)), target_schema=None, mechanic_ids=("destroy",),
        ))

        game = self.session(20261422)
        engine = game.engine
        zealot = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="ZEALOT")
        attacker = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="ATK")
        bystander = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="BY")
        destruction.destroy_permanent_refs(engine, (zealot.ref, attacker.ref), actor="A", reason="Alaborn Zealot")
        self.assertEqual("graveyard", zealot.zone)
        self.assertEqual("graveyard", attacker.zone)
        self.assertEqual("battlefield", bystander.zone)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
