"""Focused compiler, guard, behavioral, and replay tests for fam_trigger_effect Wave 2 (Unstoppable Ash + Somberwald Alpha)."""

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
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.trigger_result_templates import bound_trigger_effect_template
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.objects_stack_and_tokens import apply_effect
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.occurrence_object_results import _attack_and_tap_occurrence_dependencies
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
BLOCKED_PUMP_CARDS = ("Unstoppable Ash", "Somberwald Alpha")


class FamTriggerEffectWave2BlockedPumpTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te2-blocked-pump.sqlite3"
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

    def test_fam_te2_blocked_pump_cards_compile_exact_and_bind_strictly(self):
        for name in BLOCKED_PUMP_CARDS:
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

    def test_fam_te2_blocked_pump_guards_fail_closed(self):
        binding = fixed_counter_trigger_binding(
            "Whenever a creature you control becomes blocked, it gets +0/+5 until end of turn.",
            card_name="Unstoppable Ash",
        )
        self.assertIsNotNone(binding)
        # +0/+0 must not match.
        self.assertEqual(((None, (), None, ()), False), bound_trigger_effect_template(
            fixed_counter_trigger_binding(
                "Whenever a creature you control becomes blocked, it gets +0/+0 until end of turn.",
                card_name="Unstoppable Ash",
            ),
            "it gets +0/+0 until end of turn.",
            card_name="Unstoppable Ash",
            effect_template=lambda *_a, **_k: (None, (), None, ()),
            source_counter_variants=(),
        ))
        # Non-characteristic op on creature.becomes_blocked must fail closed.
        with self.assertRaises(ValueError):
            _attack_and_tap_occurrence_dependencies(SimpleNamespace(
                event="creature.becomes_blocked",
                event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
                effects=({"op": "draw", "player": "$controller", "count": 1, "private": True},),
                target_schema=None,
                coverage=("cr-121-drawing-a-card",),
            ))

    def test_fam_te2_blocked_pump_applies_stats_and_replays(self):
        game = self.session(20261521)
        engine = game.engine
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="ASH")
        blocked = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="BLK")
        other = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="OPP")
        base_p = int(engine._effective_card_data(blocked)["power"])
        base_t = int(engine._effective_card_data(blocked)["toughness"])

        record = self.pinned_db.lookup("Unstoppable Ash", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node = next(n for n in ir.faces[0].nodes if n.event == "creature.becomes_blocked")
        effect = dict(node.effects[0])
        self.assertEqual("$event.permanent_object", effect["card"])
        self.assertEqual((0, 5), (effect["power"], effect["toughness"]))

        item = StackItem(
            stack_id="stack-ash", ref="STACK-ASH", kind="triggered_ability", controller="A",
            label="Unstoppable Ash", source_object_id=src.object_id,
            context={"event": "creature.becomes_blocked", "currently_resolving": True},
        )
        engine.state.stack.append(item)
        apply_effect(
            engine,
            {
                **effect,
                "card": blocked.ref,
                "_runtime_source": ResolutionEffectSource(
                    stack_ref=item.ref, object_id=src.object_id,
                    logical_object_id=src.logical_object_id, card_ref=src.ref,
                ).to_dict(),
            },
            actor="A",
            operation="apply_source_characteristics_until_end_of_turn",
            reason="Unstoppable Ash",
        )
        engine.state.stack.remove(item)

        blk_data = engine._effective_card_data(blocked)
        self.assertEqual(base_p, int(blk_data["power"]))
        self.assertEqual(base_t + 5, int(blk_data["toughness"]))
        self.assertEqual(base_t, int(engine._effective_card_data(other)["toughness"]))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
