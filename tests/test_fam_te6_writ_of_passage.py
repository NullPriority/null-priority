"""Focused compiler, guard, behavioral, and replay tests for Writ of Passage (P1, fam_trigger_effect Wave 6)."""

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
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import attached_attack_power_unblockable as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave6WritOfPassageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te6-writ-of-passage.sqlite3"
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

    def test_fam_te6_writ_of_passage_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Writ of Passage", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "creature.attacks")
        self.assertEqual(rules.TEMPLATE, node.template_id)
        self.assertEqual(rules.event_condition(2), node.event_condition)
        self.assertEqual((rules.unblockable_effect(),), node.effects)
        self.assertTrue(set(rules.CAPABILITIES).issubset(node.capability_dependencies))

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

    def test_fam_te6_writ_of_passage_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE

        good = SimpleNamespace(
            event="creature.attacks",
            active_zone="battlefield",
            event_condition=rules.event_condition(2),
            effects=(rules.unblockable_effect(),),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            coverage=(
                CURRENT_ABILITY_FRAGMENT_COVERAGE,
                "intervening_condition",
                FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
            ),
            capability_dependencies=rules.CAPABILITIES,
        )
        self.assertEqual(rules.CAPABILITIES, rules.attached_attack_power_runtime_dependencies(good))
        with self.assertRaises(ValueError):
            rules.attached_attack_power_runtime_dependencies(SimpleNamespace(**{**good.__dict__, "event": "permanent.enter"}))
        with self.assertRaises(ValueError):
            rules.attached_attack_power_runtime_dependencies(SimpleNamespace(**{**good.__dict__, "target_schema": {"count": 1}}))
        with self.assertRaises(ValueError):
            rules.condition_spec(-1)
        with self.assertRaises(ValueError):
            rules.validate_condition_spec({**rules.condition_spec(2), "extra": True})

    def test_fam_te6_writ_of_passage_checks_attached_power_and_grants_unblockable_with_replay(self):
        record = self.pinned_db.lookup("Writ of Passage", fuzzy=False)
        game = self.session(20261623)
        engine = game.engine
        orig_db = engine.card_db
        orig_test_db = self.db
        engine.card_db = self.pinned_db
        self.db = self.pinned_db
        try:
            register_generated_programs(
                self.pinned_db, engine.semantics, (record,),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            bear = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="BEAR")
            aura = self.add(engine, "Writ of Passage", seat="A", zone="battlefield", ref="WRIT")
            aura.attached_to = bear.object_id
            bear.attachments.append(aura.object_id)

            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == "creature.attacks"
            )
            ctx = {
                "event": "creature.attacks",
                "card": bear.ref,
                "source_logical_object_id": aura.logical_object_id,
            }
            # Power 2 <= 2: trigger condition holds and resolution binds bear.ref unblockable.
            self.assertTrue(rules.current_attached_power_at_most_holds(engine, aura, rules.condition_spec(2), ctx))
            item = StackItem(
                stack_id="stack-writ", ref="STACK-WRIT", kind="triggered_ability", controller="A",
                label="Writ of Passage", source_object_id=aura.object_id, semantic_key=prog.key,
                context=ctx,
            )
            bound = bind_ability_resolution_ordinals(engine, item, list(prog.effects))
            self.assertEqual([{
                "op": "grant_declaration_restriction_until_end_of_turn",
                "card": bear.ref,
                "restriction": "unblockable",
            }], bound)
            engine.apply_effect(bound[0], actor="A")

            # Pump enchanted creature to 3 power (+1/+1 counter): intervening condition fails at both
            # trigger-time and resolution-time (never checks the Aura's own power).
            bear.counters["+1/+1"] = 1
            self.assertFalse(rules.current_attached_power_at_most_holds(engine, aura, rules.condition_spec(2), ctx))
            self.assertEqual([], bind_ability_resolution_ordinals(engine, item, list(prog.effects)))

            # Tampered event context must fail closed.
            bad_item = StackItem(
                stack_id="stack-writ-bad", ref="STACK-WRIT-BAD", kind="triggered_ability", controller="A",
                label="Writ of Passage", source_object_id=aura.object_id, semantic_key=prog.key,
                context={"event": "permanent.enter", "card": bear.ref},
            )
            with self.assertRaises(GameRuleError):
                bind_ability_resolution_ordinals(engine, bad_item, list(prog.effects))

            self.checkpoint(game)
            self.assertEqual(
                authoritative_state_hash(engine.state),
                authoritative_state_hash(self.replay(game, load=True).state),
            )
        finally:
            engine.card_db = orig_db
            self.db = orig_test_db


if __name__ == "__main__":
    unittest.main()
