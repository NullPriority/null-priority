"""Focused compiler, guard, behavioral, and replay tests for Aspiring Champion (P1, fam_trigger_effect Wave 10)."""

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
from quorune.rules import sacrifice_reveal_creature_demon as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave10AspiringChampionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te10-aspiring-champion.sqlite3"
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

    def _combined_db(self, orig_db):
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

        return _CombinedDb()

    def test_fam_te10_aspiring_champion_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Aspiring Champion", fuzzy=False)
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

    def test_fam_te10_aspiring_champion_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        good = SimpleNamespace(
            event=rules.EVENT,
            active_zone="battlefield",
            event_condition=rules.EVENT_CONDITION,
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
            rules.program_dependencies(SimpleNamespace(**{
                **good.__dict__, "effects": ({**rules.instruction(), rules.FIELD: True},),
            }))

    def test_fam_te10_aspiring_champion_reveals_non_demon_and_demon_with_replay(self):
        record = self.pinned_db.lookup("Aspiring Champion", fuzzy=False)
        game = self.session(20262001)
        engine = game.engine
        orig_db = engine.card_db
        orig_test_db = self.db
        combined = self._combined_db(orig_db)
        engine.card_db = combined
        self.db = combined
        try:
            register_generated_programs(
                self.pinned_db, engine.semantics, (record,),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == rules.EVENT
            )
            # Clear A's library cleanly and stage bottom->top: Plains, Grizzly Bears, Plains
            for oid in list(engine.state.players["A"].zones["library"]):
                engine.state.cards.pop(oid, None)
            engine.state.players["A"].zones["library"].clear()
            self.add(engine, "Plains", seat="A", zone="library", ref="DEEP-L")
            bear = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="BEAR-TOP")
            self.add(engine, "Plains", seat="A", zone="library", ref="TOP-L")

            champ1 = self.add(engine, "Aspiring Champion", seat="A", zone="battlefield", ref="CHAMP1")
            item1 = StackItem(
                stack_id="stack-champ1", ref="STACK-CHAMP1", kind="triggered_ability", controller="A",
                label="Ruinous Ascension", source_object_id=champ1.object_id, semantic_key=prog.key,
                context={
                    "event": rules.EVENT, "combat": True, "target_kind": "player",
                    "currently_resolving": True, "source_logical_object_id": champ1.logical_object_id,
                },
            )
            engine.state.stack.append(item1)
            # Tampered missing stack frame fails closed.
            with self.assertRaises(GameRuleError):
                rules.apply_sacrifice_reveal_creature_demon(
                    engine, {**rules.instruction(), "_runtime_source": {"stack_ref": "NO-SUCH"}},
                    actor="A", operation=rules.OPERATION, reason="bad",
                )
            start_life = engine.state.players["B"].life
            res1 = rules.apply_sacrifice_reveal_creature_demon(
                engine,
                {**rules.instruction(), "_runtime_source": {
                    "stack_ref": item1.ref, "object_id": champ1.object_id,
                    "logical_object_id": champ1.logical_object_id, "card_ref": champ1.ref,
                }},
                actor="A", operation=rules.OPERATION, reason="Ruinous Ascension",
            )
            engine.state.stack.remove(item1)
            self.assertEqual("graveyard", champ1.zone)
            self.assertEqual(bear.ref, res1)
            self.assertEqual("battlefield", bear.zone)
            # Non-Demon deals NO damage to opponent.
            self.assertEqual(start_life, engine.state.players["B"].life)

            # Demon case: Griselbrand (7/7 Demon) enters and deals 7 damage to opponent.
            for oid in list(engine.state.players["A"].zones["library"]):
                engine.state.cards.pop(oid, None)
            engine.state.players["A"].zones["library"].clear()
            demon = self.add(engine, "Griselbrand", seat="A", zone="library", ref="DEMON")
            self.add(engine, "Plains", seat="A", zone="library", ref="TOP-L2")

            champ2 = self.add(engine, "Aspiring Champion", seat="A", zone="battlefield", ref="CHAMP2")
            item2 = StackItem(
                stack_id="stack-champ2", ref="STACK-CHAMP2", kind="triggered_ability", controller="A",
                label="Ruinous Ascension", source_object_id=champ2.object_id, semantic_key=prog.key,
                context={
                    "event": rules.EVENT, "combat": True, "target_kind": "player",
                    "currently_resolving": True, "source_logical_object_id": champ2.logical_object_id,
                },
            )
            engine.state.stack.append(item2)
            res2 = rules.apply_sacrifice_reveal_creature_demon(
                engine,
                {**rules.instruction(), "_runtime_source": {
                    "stack_ref": item2.ref, "object_id": champ2.object_id,
                    "logical_object_id": champ2.logical_object_id, "card_ref": champ2.ref,
                }},
                actor="A", operation=rules.OPERATION, reason="Ruinous Ascension",
            )
            engine.state.stack.remove(item2)
            self.assertEqual("graveyard", champ2.zone)
            self.assertEqual(demon.ref, res2)
            self.assertEqual("battlefield", demon.zone)
            self.assertEqual(start_life - 7, engine.state.players["B"].life)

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
