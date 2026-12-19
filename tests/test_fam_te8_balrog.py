"""Focused compiler, guard, behavioral, and replay tests for The Balrog of Moria (P1, fam_trigger_effect Wave 8)."""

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
from quorune.rules import self_death_exile_reflexive as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave8BalrogTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te8-balrog.sqlite3"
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

    def test_fam_te8_balrog_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("The Balrog of Moria", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == rules.EVENT)
        self.assertEqual(rules.TEMPLATE, node.template_id)
        self.assertEqual((rules.instruction(),), node.effects)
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

    def test_fam_te8_balrog_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        good = SimpleNamespace(
            event=rules.EVENT,
            active_zone="battlefield",
            event_condition=None,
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
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "event": "permanent.enter.self"}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "target_schema": {"count": 1}}))
        with self.assertRaises(ValueError):
            rules.validate_child({**rules.child_effect(), "extra": True})

    def test_fam_te8_balrog_exiles_self_and_queues_reflexive_with_replay(self):
        record = self.pinned_db.lookup("The Balrog of Moria", fuzzy=False)
        game = self.session(20261801)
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
            balrog = self.add(engine, "The Balrog of Moria", seat="A", zone="graveyard", ref="BALROG")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == rules.EVENT
            )
            item = StackItem(
                stack_id="stack-balrog", ref="STACK-BALROG", kind="triggered_ability", controller="A",
                label="The Balrog of Moria", source_object_id=balrog.object_id, semantic_key=prog.key,
                context={
                    "event": "creature.dies",
                    "currently_resolving": True,
                    "graveyard_logical_object_id": balrog.logical_object_id,
                    "source_logical_object_id": balrog.logical_object_id,
                },
            )
            engine.state.stack.append(item)
            # Tampered missing stack frame fails closed.
            with self.assertRaises(GameRuleError):
                rules.apply_self_death_exile_reflexive(
                    engine,
                    {**rules.child_effect(), "_runtime_source": {"stack_ref": "NO-SUCH-STACK"}},
                    actor="A", operation=rules.OPERATION, reason="Test",
                )
            # Valid exile moves Balrog from graveyard -> exile and queues the CR 603.12 reflexive trigger.
            source_payload = {
                "stack_ref": item.ref, "object_id": balrog.object_id,
                "logical_object_id": balrog.logical_object_id, "card_ref": balrog.ref,
            }
            reflexive_ref = rules.apply_self_death_exile_reflexive(
                engine,
                {**rules.child_effect(), "_runtime_source": source_payload},
                actor="A", operation=rules.OPERATION, reason="Balrog self exile",
            )
            self.assertEqual("exile", balrog.zone)
            self.assertIsNotNone(reflexive_ref)
            # Repeated attempt after card already left graveyard does nothing (CR 400.7).
            self.assertIsNone(rules.apply_self_death_exile_reflexive(
                engine,
                {**rules.child_effect(), "_runtime_source": source_payload},
                actor="A", operation=rules.OPERATION, reason="Balrog repeat",
            ))
            engine.state.stack.remove(item)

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
