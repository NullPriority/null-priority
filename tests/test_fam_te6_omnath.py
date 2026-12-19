"""Focused compiler, guard, behavioral, and replay tests for Omnath, Locus of Creation (P1, fam_trigger_effect Wave 6)."""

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
from quorune.rules import landfall_resolution_ordinal as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave6OmnathTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te6-omnath.sqlite3"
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

    def test_fam_te6_omnath_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Omnath, Locus of Creation", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "land.enter")
        self.assertEqual(rules.TEMPLATE, node.template_id)
        self.assertEqual((rules.instruction(),), node.effects)
        self.assertEqual(rules.CONDITION, node.event_condition)
        self.assertTrue(set(rules.DEPENDENCIES).issubset(node.capability_dependencies))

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

    def test_fam_te6_omnath_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        good = SimpleNamespace(
            ability_id="trigger:front:n2",
            event="land.enter",
            active_zone="battlefield",
            event_condition=rules.CONDITION,
            effects=(rules.instruction(),),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_dependencies=rules.DEPENDENCIES,
        )
        self.assertEqual(rules.DEPENDENCIES, rules.program_dependencies(good))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "event": "permanent.enter"}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "target_schema": {"count": 1}}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "effects": ({"op": "choose_objects", rules.FIELD: True},)}))

    def test_fam_te6_omnath_resolves_ordinals_1_2_3_4_and_replays(self):
        record = self.pinned_db.lookup("Omnath, Locus of Creation", fuzzy=False)
        game = self.session(20261622)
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
            src = self.add(engine, "Omnath, Locus of Creation", seat="A", zone="battlefield", ref="OMNATH")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == "land.enter"
            )
            seen_ordinal = [0]

            def next_ordinal(_host, _item):
                seen_ordinal[0] += 1
                return seen_ordinal[0]

            item = StackItem(
                stack_id="stack-omnath", ref="STACK-OMNATH", kind="triggered_ability", controller="A",
                label="Omnath Landfall", source_object_id=src.object_id, semantic_key=prog.key,
                context={
                    "event": "land.enter", "to": "battlefield",
                    "source_logical_object_id": src.logical_object_id,
                },
            )
            # 1st resolution: gain 4 life
            b1 = rules.bind_landfall_ordinal(engine, item, list(prog.effects), next_ordinal)
            self.assertEqual([{"op": "life", "player": "$controller", "delta": 4}], b1)
            # 2nd resolution: add {W}{U}{R}{G}
            b2 = rules.bind_landfall_ordinal(engine, item, list(prog.effects), next_ordinal)
            self.assertEqual([
                {"op": "mana", "player": "$controller", "color": c, "amount": 1, "source": "$source"}
                for c in ("W", "U", "R", "G")
            ], b2)
            # 3rd resolution: 4 damage to each opponent and each planeswalker they control
            b3 = rules.bind_landfall_ordinal(engine, item, list(prog.effects), next_ordinal)
            self.assertEqual(1, len(b3))
            self.assertEqual("damage_fixed_set", b3[0]["op"])
            self.assertEqual(4, b3[0]["amount"])
            self.assertEqual("opponents", b3[0]["groups"][0]["relation"])
            self.assertEqual("opponents", b3[0]["groups"][1]["controller_relation"])
            self.assertEqual(["planeswalker"], b3[0]["groups"][1]["query"]["types_all"])
            # 4th resolution: no effect
            b4 = rules.bind_landfall_ordinal(engine, item, list(prog.effects), next_ordinal)
            self.assertEqual([], b4)
            # Tampered event context must fail closed
            bad_item = StackItem(
                stack_id="stack-omnath-bad", ref="STACK-OMNATH-BAD", kind="triggered_ability", controller="A",
                label="Omnath Landfall", source_object_id=src.object_id, semantic_key=prog.key,
                context={"event": "permanent.enter", "to": "battlefield"},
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
