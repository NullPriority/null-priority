"""Compiler, fail-closed, behavioral, and interaction tests for P1-2 Slice cards:
- Industrial Advancement (#120)
- Boonweaver Giant (#62)
- Sycorax Commander (#55)
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import boonweaver_giant as boonweaver_rules
from quorune.rules import industrial_advancement as ind_adv_rules
from quorune.rules import sycorax_commander as sycorax_rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class P1_2SliceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-2-slice.sqlite3"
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

    def _register(self, engine, card_name: str):
        record = self.pinned_db.lookup(card_name, fuzzy=False)
        register_generated_programs(
            self.pinned_db, engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        return record

    def _clear_zone(self, engine, seat: str, zone: str):
        for oid in list(engine.state.players[seat].zones[zone]):
            engine.state.cards.pop(oid, None)
        engine.state.players[seat].zones[zone].clear()

    def _assert_compiles_and_binds(self, card_name: str, rules_mod):
        record = self.pinned_db.lookup(card_name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node = next(n for n in ir.faces[0].nodes if n.event == rules_mod.EVENT)
        self.assertEqual(rules_mod.TEMPLATE, node.template_id)
        self.assertEqual((rules_mod.instruction(),), node.effects)
        self.assertTrue(set(rules_mod.DEPENDENCIES).issubset(node.capability_dependencies))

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

    def _assert_dependencies_fail_closed(self, rules_mod, bad_event: str):
        good = SimpleNamespace(
            event=rules_mod.EVENT,
            active_zone="battlefield",
            event_condition=rules_mod.EVENT_CONDITION,
            effects=(rules_mod.instruction(),),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_dependencies=rules_mod.DEPENDENCIES,
        )
        self.assertEqual(rules_mod.DEPENDENCIES, rules_mod.program_dependencies(good))
        with self.assertRaises(ValueError):
            rules_mod.program_dependencies(SimpleNamespace(**{**good.__dict__, "event": bad_event}))
        with self.assertRaises(ValueError):
            rules_mod.program_dependencies(SimpleNamespace(**{**good.__dict__, "target_schema": {"count": 1}}))
        with self.assertRaises(ValueError):
            rules_mod.program_dependencies(SimpleNamespace(**{
                **good.__dict__, "effects": ({**rules_mod.instruction(), "schema_version": True},),
            }))

    # ------------------------------------------------------------------
    # Industrial Advancement (#120)
    # ------------------------------------------------------------------

    def test_industrial_advancement_compiles_exact_and_fails_closed(self):
        self._assert_compiles_and_binds("Industrial Advancement", ind_adv_rules)
        self._assert_dependencies_fail_closed(ind_adv_rules, "permanent.enter")

    def test_industrial_advancement_sacrifices_looks_top_x_and_puts_creature(self):
        game = self.session(20261201)
        engine = game.engine
        orig_db, orig_test_db = engine.card_db, self.db
        combined = self._combined_db(orig_db)
        engine.card_db = combined
        self.db = combined
        try:
            record = self._register(engine, "Industrial Advancement")
            ench = self.add(engine, "Industrial Advancement", seat="A", zone="battlefield", ref="IND-ADV")
            fodder = self.add(engine, "Hill Giant", seat="A", zone="battlefield", ref="FODDER")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == ind_adv_rules.EVENT
            )
            self._clear_zone(engine, "A", "library")
            deep = self.add(engine, "Mountain", seat="A", zone="library", ref="DEEP-M")
            top1 = self.add(engine, "Plains", seat="A", zone="library", ref="TOP-1")
            top2 = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="TOP-2")
            top3 = self.add(engine, "Mountain", seat="A", zone="library", ref="TOP-3")
            top4 = self.add(engine, "Forest", seat="A", zone="library", ref="TOP-4")

            item = StackItem(
                stack_id="stack-ind-adv", ref="STACK-IND-ADV", kind="triggered_ability", controller="A",
                label="Industrial Advancement", source_object_id=ench.object_id, semantic_key=prog.key,
                context={"event": ind_adv_rules.EVENT, "step": "end_step", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            src = {
                "stack_ref": item.ref, "object_id": ench.object_id,
                "logical_object_id": ench.logical_object_id, "card_ref": ench.ref,
            }
            # Tampered stack frame fails closed.
            with self.assertRaises(GameRuleError):
                ind_adv_rules.apply_sacrifice(
                    engine,
                    {"op": "sacrifice", "card": fodder.ref, ind_adv_rules.SACRIFICE_FIELD: 4,
                     "_runtime_source": {"stack_ref": "NO-SUCH"}},
                    actor="A", operation="sacrifice", reason="bad",
                )
            # Sacrifice Hill Giant (MV 4).
            mv = ind_adv_rules.apply_sacrifice(
                engine,
                {"op": "sacrifice", "card": fodder.ref, ind_adv_rules.SACRIFICE_FIELD: 4,
                 "_runtime_source": src},
                actor="A", operation="sacrifice", reason="ind-adv",
            )
            self.assertEqual(4, mv)
            self.assertEqual("graveyard", engine.state.cards[fodder.object_id].zone)
            self.assertEqual(4, item.context[ind_adv_rules.CONTEXT_KEY])

            # Choose Grizzly Bears from the looked 4 cards; rest go to bottom in random order.
            looked = [
                (top4.object_id, top4.logical_object_id),
                (top3.object_id, top3.logical_object_id),
                (top2.object_id, top2.logical_object_id),
                (top1.object_id, top1.logical_object_id),
            ]
            entered = ind_adv_rules.apply_select(
                engine,
                {"op": "move", ind_adv_rules.APPLY_FIELD: 1, "player": "A",
                 "card": top2.ref, "looked": looked, "_runtime_source": src},
                actor="A", operation="move", reason="ind-adv-select",
            )
            self.assertEqual(top2.ref, entered)
            self.assertEqual("battlefield", engine.state.cards[top2.object_id].zone)
            self.assertEqual("A", engine.state.cards[top2.object_id].controller)
            # Unchosen looked cards are now at the bottom of the library with private metadata cleared.
            lib = engine.state.players["A"].zones["library"]
            self.assertEqual(deep.object_id, lib[-1])
            self.assertEqual({top1.object_id, top3.object_id, top4.object_id}, set(lib[:3]))
            for oid in lib[:3]:
                self.assertEqual([], engine.state.cards[oid].known_to)
                self.assertEqual([], engine.state.cards[oid].revealed_to)
        finally:
            engine.card_db = orig_db
            self.db = orig_test_db

    # ------------------------------------------------------------------
    # Boonweaver Giant (#62)
    # ------------------------------------------------------------------

    def test_boonweaver_giant_compiles_exact_and_fails_closed(self):
        self._assert_compiles_and_binds("Boonweaver Giant", boonweaver_rules)
        self._assert_dependencies_fail_closed(boonweaver_rules, "step.begin")

    def test_boonweaver_giant_attaches_aura_from_library_and_shuffles_and_guards_source_exit(self):
        game = self.session(20261202)
        engine = game.engine
        orig_db, orig_test_db = engine.card_db, self.db
        combined = self._combined_db(orig_db)
        engine.card_db = combined
        self.db = combined
        try:
            record = self._register(engine, "Boonweaver Giant")
            giant = self.add(engine, "Boonweaver Giant", seat="A", zone="battlefield", ref="GIANT")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == boonweaver_rules.EVENT
            )
            self._clear_zone(engine, "A", "library")
            self.add(engine, "Plains", seat="A", zone="library", ref="L1")
            aura = self.add(engine, "Rancor", seat="A", zone="library", ref="AURA-LIB")
            self.add(engine, "Forest", seat="A", zone="library", ref="L2")
            non_aura = self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="BEAR-HAND")

            item = StackItem(
                stack_id="stack-boonweaver", ref="STACK-BOONWEAVER", kind="triggered_ability", controller="A",
                label="Boonweaver Giant", source_object_id=giant.object_id, semantic_key=prog.key,
                context={
                    "event": boonweaver_rules.EVENT,
                    "currently_resolving": True,
                    "source_logical_object_id": giant.logical_object_id,
                },
            )
            engine.state.stack.append(item)
            src = {
                "stack_ref": item.ref, "object_id": giant.object_id,
                "logical_object_id": giant.logical_object_id, "card_ref": giant.ref,
            }
            # Tampered stack frame fails closed.
            with self.assertRaises(GameRuleError):
                boonweaver_rules.apply_aura_attach(
                    engine,
                    {"op": "move", boonweaver_rules.APPLY_FIELD: 1, "player": "A",
                     "card": aura.ref, "origin": "library", "logical_object_id": aura.logical_object_id,
                     "shuffle_library": True, "_runtime_source": {"stack_ref": "BAD"}},
                    actor="A", operation="move", reason="bad",
                )
            # Non-Aura card is rejected and stays in hand.
            self.assertIsNone(boonweaver_rules.apply_aura_attach(
                engine,
                {"op": "move", boonweaver_rules.APPLY_FIELD: 1, "player": "A",
                 "card": non_aura.ref, "origin": "hand", "logical_object_id": non_aura.logical_object_id,
                 "shuffle_library": False, "_runtime_source": src},
                actor="A", operation="move", reason="non-aura",
            ))
            self.assertEqual("hand", engine.state.cards[non_aura.object_id].zone)

            # Aura from library enters battlefield attached to Boonweaver Giant and clears known_to/revealed_to.
            attached_ref = boonweaver_rules.apply_aura_attach(
                engine,
                {"op": "move", boonweaver_rules.APPLY_FIELD: 1, "player": "A",
                 "card": aura.ref, "origin": "library", "logical_object_id": aura.logical_object_id,
                 "shuffle_library": True, "_runtime_source": src},
                actor="A", operation="move", reason="boonweaver-aura",
            )
            self.assertEqual(aura.ref, attached_ref)
            self.assertEqual("battlefield", engine.state.cards[aura.object_id].zone)
            self.assertEqual(giant.object_id, engine.state.cards[aura.object_id].attached_to)
            for oid in engine.state.players["A"].zones["library"]:
                self.assertEqual([], engine.state.cards[oid].known_to)
                self.assertEqual([], engine.state.cards[oid].revealed_to)

            # If Boonweaver Giant leaves the battlefield before resolution, a graveyard Aura is NOT moved.
            gy_aura = self.add(engine, "Rancor", seat="A", zone="graveyard", ref="AURA-GY")
            engine.state.cards[giant.object_id].zone = "graveyard"
            self.assertIsNone(boonweaver_rules.apply_aura_attach(
                engine,
                {"op": "move", boonweaver_rules.APPLY_FIELD: 1, "player": "A",
                 "card": gy_aura.ref, "origin": "graveyard", "logical_object_id": gy_aura.logical_object_id,
                 "shuffle_library": False, "_runtime_source": src},
                actor="A", operation="move", reason="boonweaver-gone",
            ))
            self.assertEqual("graveyard", engine.state.cards[gy_aura.object_id].zone)
        finally:
            engine.card_db = orig_db
            self.db = orig_test_db

    # ------------------------------------------------------------------
    # Sycorax Commander (#55)
    # ------------------------------------------------------------------

    def test_sycorax_commander_compiles_exact_and_fails_closed(self):
        self._assert_compiles_and_binds("Sycorax Commander", sycorax_rules)
        self._assert_dependencies_fail_closed(sycorax_rules, "step.begin")

    def test_sycorax_commander_wheel_and_damage_branches(self):
        game = self.session(20261203)
        engine = game.engine
        orig_db, orig_test_db = engine.card_db, self.db
        combined = self._combined_db(orig_db)
        engine.card_db = combined
        self.db = combined
        try:
            record = self._register(engine, "Sycorax Commander")
            syc = self.add(engine, "Sycorax Commander", seat="A", zone="battlefield", ref="SYC")
            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == sycorax_rules.EVENT
            )
            item = StackItem(
                stack_id="stack-syc", ref="STACK-SYC", kind="triggered_ability", controller="A",
                label="Sycorax Commander", source_object_id=syc.object_id, semantic_key=prog.key,
                context={"event": sycorax_rules.EVENT, "currently_resolving": True},
            )
            engine.state.stack.append(item)
            src = {
                "stack_ref": item.ref, "object_id": syc.object_id,
                "logical_object_id": syc.logical_object_id, "card_ref": syc.ref,
            }
            # Tampered stack frame fails closed.
            with self.assertRaises(GameRuleError):
                sycorax_rules.apply_branch(
                    engine,
                    {"op": "move", sycorax_rules.APPLY_FIELD: 1, "branch": "wheel",
                     "opponent": "B", "_runtime_source": {"stack_ref": "BAD"}},
                    actor="A", operation="move", reason="bad",
                )
            # Option A ("wheel"): opponent B has 4 cards -> discards 4, draws 3.
            self._clear_zone(engine, "B", "hand")
            for i in range(4):
                self.add(engine, "Plains", seat="B", zone="hand", ref=f"B-HAND-{i}")
            discarded = sycorax_rules.apply_branch(
                engine,
                {"op": "move", sycorax_rules.APPLY_FIELD: 1, "branch": "wheel",
                 "opponent": "B", "_runtime_source": src},
                actor="A", operation="move", reason="syc-wheel",
            )
            self.assertEqual(4, discarded)
            self.assertEqual(3, len(engine.state.players["B"].zones["hand"]))

            # Option B ("damage"): opponent B now has 3 cards -> takes 3 damage.
            life_before = engine.state.players["B"].life
            dealt = sycorax_rules.apply_branch(
                engine,
                {"op": "move", sycorax_rules.APPLY_FIELD: 1, "branch": "damage",
                 "opponent": "B", "_runtime_source": src},
                actor="A", operation="move", reason="syc-damage",
            )
            self.assertEqual(3, dealt)
            self.assertEqual(life_before - 3, engine.state.players["B"].life)
        finally:
            engine.card_db = orig_db
            self.db = orig_test_db


if __name__ == "__main__":
    unittest.main()
