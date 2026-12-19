"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 10 (Dreamstealer + Needle Specter)."""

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
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.affected_player_discard_capability_shapes import (
    fixed_context_player_discard_node_capabilities,
    is_closed_fixed_bound_discard_program,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.values import resolve_semantic_value
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
DISCARD_CARDS = ("Dreamstealer", "Needle Specter")


class Batch10Wave10DiscardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w10-discard.sqlite3"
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

    def test_b10w10_dreamstealer_and_needle_specter_compile_exact_and_bind_strictly(self):
        for name in DISCARD_CARDS:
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

    def test_b10w10_context_amount_discard_fails_closed_outside_combat_player_damage(self):
        record = self.pinned_db.lookup("Dreamstealer", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node = next(n for n in ir.faces[0].nodes if n.effects and n.effects[0].get("count") == "$context.amount")
        effect = node.effects[0]
        self.assertEqual(["$context.target"], effect["players"])
        self.assertEqual("$context.amount", effect["count"])
        self.assertTrue(effect["hidden"])

        # Non-$context.target player slot must reject $context.amount.
        self.assertEqual((), fixed_context_player_discard_node_capabilities(
            effects=({**effect, "players": ["$context.player"]},),
            target_schema=None,
            mechanic_ids=node.mechanics,
        ))
        self.assertEqual((), fixed_context_player_discard_node_capabilities(
            effects=({**effect, "players": ["$context.defending_player"]},),
            target_schema=None,
            mechanic_ids=node.mechanics,
        ))

        # Valid combat player damage program passes closure.
        good_prog = SimpleNamespace(
            effects=node.effects,
            target_schema=None,
            coverage=node.mechanics,
            capability_dependencies=node.capability_dependencies,
            event=node.event,
            event_condition=node.event_condition,
        )
        self.assertTrue(is_closed_fixed_bound_discard_program(good_prog))

        # Non-combat or non-damage event fails closed.
        bad_event_prog = SimpleNamespace(**{**good_prog.__dict__, "event": "step.begin"})
        self.assertFalse(is_closed_fixed_bound_discard_program(bad_event_prog))
        bad_cond_prog = SimpleNamespace(**{**good_prog.__dict__, "event_condition": {"field": "combat", "op": "eq", "value": False}})
        self.assertFalse(is_closed_fixed_bound_discard_program(bad_cond_prog))

    def test_b10w10_combat_damage_amount_resolves_and_discards_privately_with_replay(self):
        game = self.session(20261101)
        engine = game.engine
        h1 = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="H1")
        h2 = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="H2")
        h3 = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="H3")
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="SRC")

        record = self.pinned_db.lookup("Needle Specter", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node = next(n for n in ir.faces[0].nodes if n.effects and n.effects[0].get("count") == "$context.amount")
        raw_effect = dict(node.effects[0])

        item = StackItem(
            stack_id="stack-ns",
            ref="STACK-NS",
            kind="triggered_ability",
            controller="A",
            label="Needle Specter",
            source_object_id=src.object_id,
            context={
                "event": "damage.dealt",
                "target": "B",
                "player": "B",
                "amount": 2,
                "combat": True,
                "target_kind": "player",
                "currently_resolving": True,
            },
        )
        engine.state.stack.append(item)
        resolved = {k: resolve_semantic_value(engine, v, item) for k, v in raw_effect.items()}
        self.assertEqual(["B"], resolved["players"])
        self.assertEqual(2, resolved["count"])
        continuation = {
            "stack_ref": item.ref,
            "effects": [],
            "destination": "graveyard",
            "note": "Needle Specter",
            "semantic_frame": engine._semantic_frame(item, instruction_pointer=0),
        }
        engine._issue_apnap_choice(effect=resolved, continuation=continuation)

        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual(["B"], decision.actors)
        self.assertEqual(2, decision.payload_by_actor["B"]["count"])
        self.assertNotIn("A", decision.payload_by_actor)

        # Seat B chooses 2 cards to discard privately.
        result = game.act("pilot:B", {"action_id": "choose", "cards": [h1.ref, h2.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", h1.zone)
        self.assertEqual("graveyard", h2.zone)
        self.assertEqual("hand", h3.zone)
        engine.state.stack = [s for s in engine.state.stack if s.ref != item.ref]

        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
