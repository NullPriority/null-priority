"""Focused compiler, guard, behavioral, and replay tests for Betor, Kin to All (P1, fam_trigger_effect Wave 9)."""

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
from quorune.rules import end_step_total_toughness as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave9BetorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te9-betor.sqlite3"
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

    def test_fam_te9_betor_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Betor, Kin to All", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == rules.EVENT)
        self.assertEqual(rules.TEMPLATE, node.template_id)
        self.assertEqual(rules.event_condition(10), node.event_condition)
        self.assertEqual((rules.instruction(),), node.effects)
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

    def test_fam_te9_betor_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE

        good = SimpleNamespace(
            event=rules.EVENT,
            active_zone="battlefield",
            event_condition=rules.event_condition(10),
            effects=(rules.instruction(),),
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
        self.assertEqual(rules.CAPABILITIES, rules.program_dependencies(good))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "event": "step.end"}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "event_condition": rules.event_condition(9)}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "target_schema": {"count": 1}}))
        with self.assertRaises(ValueError):
            rules.validate_condition_spec({**rules.condition_spec(10), "extra": True})

    def test_fam_te9_betor_evaluates_all_toughness_thresholds_with_replay(self):
        record = self.pinned_db.lookup("Betor, Kin to All", fuzzy=False)
        game = self.session(20261901)
        engine = game.engine
        orig_db = engine.card_db
        orig_test_db = self.db
        self_pinned = self.pinned_db

        class _CombinedDb:
            def __getattr__(self, name):
                return getattr(self_pinned, name)

            def lookup(self, name, *args, **kwargs):
                try:
                    return self_pinned.lookup(name, *args, **kwargs)
                except KeyError:
                    return orig_db.lookup(name, *args, **kwargs)

            def by_oracle_id(self, oracle_id):
                try:
                    return self_pinned.by_oracle_id(oracle_id)
                except KeyError:
                    return orig_db.by_oracle_id(oracle_id)

        combined = _CombinedDb()
        engine.card_db = combined
        self.db = combined
        try:
            register_generated_programs(
                self_pinned, engine.semantics, (record,),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            betor = self.add(engine, "Betor, Kin to All", seat="A", zone="battlefield", ref="BETOR")
            own_bear = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="OWN-BEAR")
            opp_bear = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="OPP-BEAR")
            own_bear.tapped = True
            opp_bear.tapped = True

            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == rules.EVENT
            )
            item = StackItem(
                stack_id="stack-betor", ref="STACK-BETOR", kind="triggered_ability", controller="A",
                label="Betor, Kin to All", source_object_id=betor.object_id, semantic_key=prog.key,
                context={"event": rules.EVENT, "step": "end_step"},
            )
            # Total toughness = Betor (7) + own_bear (2) = 9 < 10: condition fails and no effects.
            self.assertEqual(9, rules.total_toughness_for(engine, "A"))
            self.assertFalse(rules.current_total_toughness_holds(engine, betor, rules.condition_spec(10)))
            self.assertEqual([], bind_ability_resolution_ordinals(engine, item, list(prog.effects)))

            # +1/+1 counter -> 10: draw 1 only.
            own_bear.counters["+1/+1"] = 1
            self.assertTrue(rules.current_total_toughness_holds(engine, betor, rules.condition_spec(10)))
            b10 = bind_ability_resolution_ordinals(engine, item, list(prog.effects))
            self.assertEqual(["draw"], [e["op"] for e in b10])

            # +11/+11 -> 20: draw 1 + untap own creatures only (opponent stays tapped!).
            own_bear.counters["+1/+1"] = 11
            b20 = bind_ability_resolution_ordinals(engine, item, list(prog.effects))
            self.assertEqual(["draw", "set_public_tap_state"], [e["op"] for e in b20])
            engine.apply_effect(b20[1], actor="A")
            self.assertFalse(own_bear.tapped)
            self.assertTrue(opp_bear.tapped)

            # +31/+31 -> 40: draw 1 + untap own creatures + opponents lose half life rounded up.
            own_bear.counters["+1/+1"] = 31
            engine.state.players["B"].life = 39
            b40 = bind_ability_resolution_ordinals(engine, item, list(prog.effects))
            self.assertEqual(["draw", "set_public_tap_state", "lose_life"], [e["op"] for e in b40])
            engine.apply_effect(b40[2], actor="A")
            # ceil(39 / 2) = 20 lost -> 19 remaining.
            self.assertEqual(19, engine.state.players["B"].life)

            # Tampered step context must fail closed.
            bad_item = StackItem(
                stack_id="stack-betor-bad", ref="STACK-BETOR-BAD", kind="triggered_ability", controller="A",
                label="Betor, Kin to All", source_object_id=betor.object_id, semantic_key=prog.key,
                context={"event": rules.EVENT, "step": "upkeep"},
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
