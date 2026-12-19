"""Focused compiler, guard, behavioral, and replay tests for Kethek, Crucible Goliath (P1, fam_trigger_effect Wave 11)."""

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
from quorune.rules import end_step_sacrifice_reveal_lesser as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave11KethekTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te11-kethek.sqlite3"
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

    def test_fam_te11_kethek_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Kethek, Crucible Goliath", fuzzy=False)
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

    def test_fam_te11_kethek_dependencies_fail_closed(self):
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
                **good.__dict__, "effects": ({**rules.instruction(), "schema_version": True},),
            }))

    def test_fam_te11_kethek_sacrifices_other_and_reveals_nonlegendary_lesser_mv_with_replay(self):
        record = self.pinned_db.lookup("Kethek, Crucible Goliath", fuzzy=False)
        game = self.session(20262102)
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
            kethek = self.add(engine, "Kethek, Crucible Goliath", seat="A", zone="battlefield", ref="KETHEK")
            fodder = self.add(engine, "Hill Giant", seat="A", zone="battlefield", ref="FODDER")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == rules.EVENT
            )
            # Stage A's library bottom->top:
            # deep: Mountain | hit: Grizzly Bears (MV 2, nonlegendary) |
            # skips: Thalia (MV 2, legendary), Air Elemental (MV 5 >= 4), Plains (land)
            for oid in list(engine.state.players["A"].zones["library"]):
                engine.state.cards.pop(oid, None)
            engine.state.players["A"].zones["library"].clear()
            deep = self.add(engine, "Mountain", seat="A", zone="library", ref="DEEP-M")
            bear = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="BEAR-HIT")
            skip_leg = self.add(engine, "Thalia, Guardian of Thraben", seat="A", zone="library", ref="SKIP-LEG")
            skip_big = self.add(engine, "Air Elemental", seat="A", zone="library", ref="SKIP-BIG")
            skip_land = self.add(engine, "Plains", seat="A", zone="library", ref="SKIP-LAND")

            item = StackItem(
                stack_id="stack-kethek", ref="STACK-KETHEK", kind="triggered_ability", controller="A",
                label="Kethek, Crucible Goliath", source_object_id=kethek.object_id, semantic_key=prog.key,
                context={"event": rules.EVENT, "step": "end_step", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            source_payload = {
                "stack_ref": item.ref, "object_id": kethek.object_id,
                "logical_object_id": kethek.logical_object_id, "card_ref": kethek.ref,
            }
            # Tampered missing stack frame fails closed.
            with self.assertRaises(GameRuleError):
                rules.apply_sacrifice_reveal_lesser(
                    engine,
                    {"op": "sacrifice", "card": fodder.ref, rules.REVEAL_FIELD: 4,
                     "_runtime_source": {"stack_ref": "NO-SUCH"}},
                    actor="A", operation="sacrifice", reason="bad",
                )
            # Trying to sacrifice Kethek itself ("another creature") is rejected and moves nothing.
            self.assertIsNone(rules.apply_sacrifice_reveal_lesser(
                engine,
                {"op": "sacrifice", "card": kethek.ref, rules.REVEAL_FIELD: 4,
                 "_runtime_source": source_payload},
                actor="A", operation="sacrifice", reason="self",
            ))
            self.assertEqual("battlefield", kethek.zone)

            # Valid sacrifice of Hill Giant (MV 4) skips land, MV 5 creature, and legendary MV 2 creature.
            res = rules.apply_sacrifice_reveal_lesser(
                engine,
                {"op": "sacrifice", "card": fodder.ref, rules.REVEAL_FIELD: 4,
                 "_runtime_source": source_payload},
                actor="A", operation="sacrifice", reason="Kethek",
            )
            engine.state.stack.remove(item)
            self.assertEqual("graveyard", fodder.zone)
            self.assertEqual(bear.ref, res)
            self.assertEqual("battlefield", bear.zone)
            lib = engine.state.players["A"].zones["library"]
            self.assertEqual(deep.object_id, lib[-1])
            self.assertEqual(
                {skip_leg.object_id, skip_big.object_id, skip_land.object_id},
                set(lib[:3]),
            )
            for oid in lib[:3]:
                self.assertEqual([], engine.state.cards[oid].known_to)
                self.assertEqual([], engine.state.cards[oid].revealed_to)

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
