"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 10c (Dripping Dead + Toxin Sliver + triggers)."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import setup_bound_effect_program_cls
from quorune import destruction
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.damage_recipient_model import DAMAGE_PERMANENT_OBJECT
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.damage_permanent_recipients import (
    DAMAGED_CREATURE_DESTROY_TEMPLATE,
    damage_permanent_runtime_dependencies,
    damaged_creature_destroy_effect,
    damaged_creature_destroy_node_capabilities,
)
from quorune.semantics import SemanticRegistry
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
EXACT_CARDS = ("Dripping Dead", "Toxin Sliver")
PARTIAL_TRIGGER_CLEARED = ("Grotesque Hybrid", "Phage the Untouchable")


class Batch10Wave10CombatDestroyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_effect_program_cls(cls, "b10-w10-combat-destroy.sqlite3", PINNED_DB)

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def test_b10w10_dripping_dead_and_toxin_sliver_compile_exact_and_bind_strictly(self):
        for name in EXACT_CARDS:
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

        for name in PARTIAL_TRIGGER_CLEARED:
            with self.subTest(partial_card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                trigger_nodes = [
                    n for n in ir.faces[0].nodes
                    if n.effects and n.effects[0] == damaged_creature_destroy_effect(regeneration_prohibited=True)
                ]
                self.assertEqual(1, len(trigger_nodes), name)
                self.assertTrue(trigger_nodes[0].exact, name)

    def test_b10w10_damaged_creature_destroy_no_regen_guards_fail_closed(self):
        effect = damaged_creature_destroy_effect(regeneration_prohibited=True)
        self.assertEqual(
            {"op": "destroy", "card": DAMAGE_PERMANENT_OBJECT, "regeneration_prohibited": True},
            effect,
        )
        # Missing regeneration-prohibition mechanic fails closed.
        self.assertEqual((), damaged_creature_destroy_node_capabilities(
            effects=(effect,), target_schema=None, mechanic_ids=("destroy",),
        ))
        # Targets disallowed.
        self.assertEqual((), damaged_creature_destroy_node_capabilities(
            effects=(effect,), target_schema={"count": 1}, mechanic_ids=("destroy", "regeneration-prohibition"),
        ))
        self.assertEqual((), damaged_creature_destroy_node_capabilities(
            effects=(effect,), target_schema=None, mechanic_ids=("destroy", "regeneration-prohibition", "cr-115-targets"),
        ))

        record = self.pinned_db.lookup("Toxin Sliver", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node = ir.faces[0].nodes[0]
        self.assertIn("permanent.destroy.regeneration_prohibition", node.capability_dependencies)

        # Non-combat subtype damage trigger must fail closed.
        bad_prog = SimpleNamespace(
            effects=(effect,),
            event="damage.dealt",
            active_zone="battlefield",
            target_schema=None,
            event_condition={
                "all": [
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "source_subtypes", "op": "contains_any", "value": ["sliver"]},
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                ]
            },
            coverage=("destroy", "regeneration-prohibition"),
            cost_schema=None,
            handlers=(),
            trigger_limit=None,
        )
        with self.assertRaises(ValueError):
            damage_permanent_runtime_dependencies(bad_prog)

    def test_b10w10_damaged_creature_destroy_no_regen_bypasses_regeneration_and_replays(self):
        game = self.session(20261103)
        engine = game.engine
        victim = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="VICTIM")
        victim.regeneration_shields = 1
        effect = damaged_creature_destroy_effect(regeneration_prohibited=True)
        self.assertTrue(effect["regeneration_prohibited"])
        destruction.destroy_permanent_refs(
            engine,
            (victim.ref,),
            actor="A",
            reason="Dripping Dead",
            regeneration_prohibited=effect["regeneration_prohibited"],
        )
        self.assertEqual("graveyard", victim.zone)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
