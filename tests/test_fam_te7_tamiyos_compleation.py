"""Focused compiler, guard, behavioral, and replay tests for Tamiyo's Compleation (P1, fam_trigger_effect Wave 7)."""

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
from quorune.rules import tap_enchanted_unattach_equipment as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave7TamiyosCompleationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te7-tamiyos-compleation.sqlite3"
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

    def test_fam_te7_tamiyo_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Tamiyo's Compleation", fuzzy=False)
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

    def test_fam_te7_tamiyo_dependencies_fail_closed(self):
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
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "event": "creature.attacks"}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**good.__dict__, "target_schema": {"count": 1}}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{
                **good.__dict__, "effects": ({**rules.instruction(), rules.FIELD: True},),
            }))

    def test_fam_te7_tamiyo_taps_and_unattaches_only_equipment_with_replay(self):
        record = self.pinned_db.lookup("Tamiyo's Compleation", fuzzy=False)
        game = self.session(20261701)
        engine = game.engine
        orig_db = engine.card_db
        orig_test_db = self.db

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

        self_pinned = self.pinned_db
        combined = _CombinedDb()
        engine.card_db = combined
        self.db = combined
        try:
            register_generated_programs(
                self.pinned_db, engine.semantics, (record,),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            bear = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="BEAR")
            aura_on_bear = self.add(engine, "Tamiyo's Compleation", seat="A", zone="battlefield", ref="TAMIYO-BEAR")
            aura_on_bear.attached_to = bear.object_id
            bear.attachments.append(aura_on_bear.object_id)

            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == rules.EVENT
            )
            item_bear = StackItem(
                stack_id="stack-tamiyo-bear", ref="STACK-TAMIYO-BEAR", kind="triggered_ability", controller="A",
                label="Tamiyo's Compleation", source_object_id=aura_on_bear.object_id, semantic_key=prog.key,
                context={"event": "permanent.enter", "source_logical_object_id": aura_on_bear.logical_object_id},
            )
            bound_bear = bind_ability_resolution_ordinals(engine, item_bear, list(prog.effects))
            self.assertEqual([{"op": "tap", "card": bear.ref}], bound_bear)
            engine.apply_effect(bound_bear[0], actor="A")
            self.assertTrue(bear.tapped)

            # Equipment case: tap Equipment AND unattach it from creature, keeping Aura attached to Equipment.
            equip = self.add(engine, "Short Sword", seat="A", zone="battlefield", ref="SWORD")
            equip.attached_to = bear.object_id
            bear.attachments.append(equip.object_id)
            aura_on_equip = self.add(engine, "Tamiyo's Compleation", seat="A", zone="battlefield", ref="TAMIYO-EQ")
            aura_on_equip.attached_to = equip.object_id
            equip.attachments.append(aura_on_equip.object_id)

            item_equip = StackItem(
                stack_id="stack-tamiyo-eq", ref="STACK-TAMIYO-EQ", kind="triggered_ability", controller="A",
                label="Tamiyo's Compleation", source_object_id=aura_on_equip.object_id, semantic_key=prog.key,
                context={"event": "permanent.enter", "source_logical_object_id": aura_on_equip.logical_object_id},
            )
            bound_equip = bind_ability_resolution_ordinals(engine, item_equip, list(prog.effects))
            self.assertEqual(
                [{"op": "tap", "card": equip.ref}, {"op": "unattach", "source": equip.ref}],
                bound_equip,
            )
            for eff in bound_equip:
                engine.apply_effect(eff, actor="A")
            self.assertTrue(equip.tapped)
            self.assertIsNone(equip.attached_to)
            self.assertEqual(equip.object_id, aura_on_equip.attached_to)

            # Tampered event context must fail closed.
            bad_item = StackItem(
                stack_id="stack-tamiyo-bad", ref="STACK-TAMIYO-BAD", kind="triggered_ability", controller="A",
                label="Tamiyo's Compleation", source_object_id=aura_on_equip.object_id, semantic_key=prog.key,
                context={"event": "creature.attacks"},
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

    def test_p1_28_tamiyo_blink_does_not_tap_new_incarnations_enchanted_permanent(self):
        record = self.pinned_db.lookup("Tamiyo's Compleation", fuzzy=False)
        game = self.session(20261728)
        engine = game.engine
        orig_db = engine.card_db
        orig_test_db = self.db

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

        self_pinned = self.pinned_db
        combined = _CombinedDb()
        engine.card_db = combined
        self.db = combined
        try:
            register_generated_programs(
                self.pinned_db, engine.semantics, (record,),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            bear = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="BEAR-NEW")
            aura = self.add(engine, "Tamiyo's Compleation", seat="A", zone="battlefield", ref="TAMIYO-BLINK")
            aura.attached_to = bear.object_id
            bear.attachments.append(aura.object_id)

            prog = next(
                p for p in engine.semantics.programs_for_oracle(record.oracle_id)
                if p.event == rules.EVENT
            )
            # Trigger sealed an older logical_object_id before the Aura blinked onto BEAR-NEW.
            stale_item = StackItem(
                stack_id="stack-tamiyo-stale", ref="STACK-TAMIYO-STALE", kind="triggered_ability", controller="A",
                label="Tamiyo's Compleation", source_object_id=aura.object_id, semantic_key=prog.key,
                context={"event": "permanent.enter", "source_logical_object_id": f"{aura.logical_object_id}-stale"},
            )
            self.assertEqual([], bind_ability_resolution_ordinals(engine, stale_item, list(prog.effects)))
            self.assertFalse(bear.tapped)

            # Missing source_logical_object_id must not fall through to self-compare on live.
            missing_id_item = StackItem(
                stack_id="stack-tamiyo-noid", ref="STACK-TAMIYO-NOID", kind="triggered_ability", controller="A",
                label="Tamiyo's Compleation", source_object_id=aura.object_id, semantic_key=prog.key,
                context={"event": "permanent.enter"},
            )
            self.assertEqual([], bind_ability_resolution_ordinals(engine, missing_id_item, list(prog.effects)))
            self.assertFalse(bear.tapped)
        finally:
            engine.card_db = orig_db
            self.db = orig_test_db


if __name__ == "__main__":
    unittest.main()
