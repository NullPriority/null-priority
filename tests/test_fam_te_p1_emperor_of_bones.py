"""Focused compiler, guard, live E2E, and replay tests for Emperor of Bones (P1)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.counter_placement import place_counters_on_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import card_has_current_exile_link
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import linked_exile_counter_reanimate as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectP1EmperorOfBonesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        pinned = CardDatabase(PINNED_DB)
        try:
            rec = pinned.lookup("Emperor of Bones", fuzzy=False)
            extra = Path(cls.temporary.name) / "emperor-of-bones.json"
            extra.write_text(json.dumps({
                "schema_version": 1,
                "fixture_kind": "public_exact_list_card_data",
                "source": "candidate287/catalog/cards.sqlite3",
                "cards": [{
                    "oracle_id": rec.oracle_id,
                    "name": rec.name,
                    "mana_cost": rec.mana_cost,
                    "cmc": rec.mana_value,
                    "type_line": rec.type_line,
                    "oracle_text": rec.oracle_text,
                    "power": rec.power,
                    "toughness": rec.toughness,
                    "loyalty": rec.loyalty,
                    "defense": rec.defense,
                    "colors": list(rec.colors),
                    "color_identity": list(rec.color_identity),
                    "keywords": list(rec.keywords),
                    "produced_mana": list(rec.produced_mana),
                    "layout": rec.layout,
                    "released_at": rec.released_at,
                    "legalities": dict(rec.legalities),
                }],
            }), encoding="utf-8")
        finally:
            pinned.close()
        path = Path(cls.temporary.name) / "fam-te-p1-emperor-of-bones.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            extra,
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = cls.db
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_emperor_of_bones_compiles_exact_and_binds_strictly(self):
        record = self.db.lookup("Emperor of Bones", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        exile_node = next(n for n in ir.faces[0].nodes if n.event == rules.EXILE_EVENT)
        reanim_node = next(n for n in ir.faces[0].nodes if n.event == rules.REANIMATE_EVENT)
        self.assertEqual(rules.EXILE_TEMPLATE, exile_node.template_id)
        self.assertEqual((rules.exile_instruction(),), exile_node.effects)
        self.assertEqual(rules.REANIMATE_TEMPLATE, reanim_node.template_id)
        self.assertEqual((rules.reanimate_instruction(),), reanim_node.effects)
        self.assertTrue(set(rules.EXILE_DEPENDENCIES).issubset(exile_node.capability_dependencies))
        self.assertTrue(set(rules.REANIMATE_DEPENDENCIES).issubset(reanim_node.capability_dependencies))

        program = compile_best_available_card_program(
            self.db, record,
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

    def test_emperor_of_bones_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        exile_good = SimpleNamespace(
            ability_id="trigger:front:n1",
            event=rules.EXILE_EVENT,
            active_zone="battlefield",
            event_condition=rules.EXILE_CONDITION,
            effects=(rules.exile_instruction(),),
            target_schema=rules.EXILE_TARGET_SCHEMA,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_dependencies=rules.EXILE_DEPENDENCIES,
        )
        reanim_good = SimpleNamespace(
            ability_id="trigger:front:n3",
            event=rules.REANIMATE_EVENT,
            active_zone="battlefield",
            event_condition=rules.REANIMATE_CONDITION,
            effects=(rules.reanimate_instruction(),),
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_dependencies=rules.REANIMATE_DEPENDENCIES,
        )
        self.assertEqual(rules.EXILE_DEPENDENCIES, rules.program_dependencies(exile_good))
        self.assertEqual(rules.REANIMATE_DEPENDENCIES, rules.program_dependencies(reanim_good))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**exile_good.__dict__, "target_schema": None}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{**reanim_good.__dict__, "event": "step.begin"}))
        with self.assertRaises(ValueError):
            rules.program_dependencies(SimpleNamespace(**{
                **exile_good.__dict__,
                "effects": (rules.exile_instruction(), rules.reanimate_instruction()),
            }))

    def test_emperor_of_bones_exiles_reanimates_with_finality_haste_and_sacrifices_and_replays(self):
        record = self.db.lookup("Emperor of Bones", fuzzy=False)
        game = self.session(20261901)
        engine = game.engine
        register_generated_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        emperor = self.add(engine, "Emperor of Bones", seat="A", zone="battlefield", ref="EMP")
        gy_body = self.add(engine, "Generic Bound Body", seat="B", zone="graveyard", ref="GY-BODY")
        unlinked = self.add(engine, "Generic Bound Body", seat="B", zone="exile", ref="UNLINKED")

        exile_prog = next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == rules.EXILE_EVENT
        )
        reanim_prog = next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == rules.REANIMATE_EVENT
        )
        self.assertTrue(engine.semantic_program_is_current_trusted(exile_prog))
        self.assertTrue(engine.semantic_program_is_current_trusted(reanim_prog))

        bad_item = StackItem(
            stack_id="stack-eb-bad", ref="STACK-EB-BAD", kind="triggered_ability", controller="A",
            label="Bad EB", source_object_id=emperor.object_id, semantic_key=reanim_prog.key,
            context={"event": "counter.put", "counter": "-1/-1", "amount": 1},
        )
        with self.assertRaises(GameRuleError):
            bind_ability_resolution_ordinals(engine, bad_item, list(reanim_prog.effects))

        # 1. Beginning of combat trigger exiles gy_body and records CR 607 link.
        self.prepare(game, active="A")
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.stack.clear()
        engine.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
        engine._enter_step()
        engine.pump()

        # Submit target nomination for gy_body if prompted.
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision, "expected beginning-of-combat trigger decision")
        if decision.kind == "semantic.target":
            principal = game.pending_principals()[0]
            payload = decision.payload_by_actor.get("A", {})
            res = game.act(principal, {"action_id": "choose", "targets": [gy_body.ref]})
            self.assertTrue(res.ok, f"{res.summary} payload={payload!r}")
        else:
            self.fail(f"Unexpected decision kind={decision.kind!r} payload={decision.payload_by_actor.get('A')!r}")
        self.checkpoint(game)
        self.resolve(game)
        self.assertEqual("exile", engine.state.cards[gy_body.object_id].zone)
        self.assertTrue(card_has_current_exile_link(
            engine.state.cards[gy_body.object_id],
            source_incarnation=emperor.logical_object_id,
            ability_pair=rules.ABILITY_PAIR,
        ))
        self.assertFalse(card_has_current_exile_link(
            engine.state.cards[unlinked.object_id],
            source_incarnation=emperor.logical_object_id,
            ability_pair=rules.ABILITY_PAIR,
        ))

        # 2. Putting a +1/+1 counter on Emperor triggers reanimation with finality counter + haste + delayed end-step sac.
        place_counters_on_refs(
            engine, actor="A", object_refs=(emperor.ref,),
            counter_name="+1/+1", amount=1, reason="test counter", source_ref=emperor.ref,
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._grant_priority("A")
        engine.pump()
        reanim_triggers = [i for i in engine.state.stack if i.semantic_key == reanim_prog.key]
        self.assertEqual(1, len(reanim_triggers))
        self.checkpoint(game)
        self.resolve(game)

        reanimated = engine.state.cards[gy_body.object_id]
        self.assertEqual("battlefield", reanimated.zone)
        self.assertEqual("A", reanimated.controller)
        self.assertEqual(1, reanimated.counters.get("finality", 0))
        self.assertEqual("exile", engine.state.cards[unlinked.object_id].zone)
        eff = engine._effective_card_data(reanimated)
        self.assertIn("Haste", eff.get("keywords", ()))
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

        # 3. Entering the next end step triggers delayed sacrifice -> finality counter exiles it instead of graveyard!
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.stack.clear()
        engine.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        engine._enter_step()
        engine.pump()
        self.assertTrue(any("Delayed sacrifice" in i.label for i in engine.state.stack))
        self.checkpoint(game)
        self.resolve(game)
        self.assertEqual("exile", engine.state.cards[gy_body.object_id].zone)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_emperor_of_bones_prompts_player_choice_when_multiple_linked_creatures_and_replays(self):
        record = self.db.lookup("Emperor of Bones", fuzzy=False)
        game = self.session(20261902)
        engine = game.engine
        register_generated_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        emperor = self.add(engine, "Emperor of Bones", seat="A", zone="battlefield", ref="EMP")
        gy_first = self.add(engine, "Generic Bound Body", seat="B", zone="graveyard", ref="GY-1")
        gy_second = self.add(engine, "Generic Bound Body", seat="C", zone="graveyard", ref="GY-2")

        reanim_prog = next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == rules.REANIMATE_EVENT
        )

        # Exile both creatures through the real beginning-of-combat linked trigger.
        for target in (gy_first, gy_second):
            self.prepare(game, active="A")
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine.state.stack.clear()
            engine.state.phase_index = TURN_STEPS.index(("combat", "beginning_combat"))
            engine._enter_step()
            engine.pump()
            decision = engine.state.pending_decision
            self.assertIsNotNone(decision)
            self.assertEqual("semantic.target", decision.kind)
            res = game.act(game.pending_principals()[0], {"action_id": "choose", "targets": [target.ref]})
            self.assertTrue(res.ok, res.summary)
            self.checkpoint(game)
            self.resolve(game)
            self.assertEqual("exile", engine.state.cards[target.object_id].zone)

        # Putting a +1/+1 counter on Emperor with 2 linked exiled creatures MUST prompt semantic.choice.
        place_counters_on_refs(
            engine, actor="A", object_refs=(emperor.ref,),
            counter_name="+1/+1", amount=1, reason="test counter multi", source_ref=emperor.ref,
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._grant_priority("A")
        engine.pump()
        self.assertEqual(1, len([i for i in engine.state.stack if i.semantic_key == reanim_prog.key]))
        self.checkpoint(game)
        decision = self.resolve(game)
        self.assertIsNotNone(decision, "expected semantic.choice when 2 linked creatures are exiled")
        self.assertEqual("semantic.choice", decision.kind)
        payload = decision.payload_by_actor.get("A", {})
        schema = payload["legal_actions"][0]["choice_schema"]
        self.assertEqual(["GY-1", "GY-2"], sorted(schema["legal_refs"]))

        # Controller explicitly chooses the 2nd linked exiled creature (GY-2).
        res = game.act(game.pending_principals()[0], {"action_id": "choose", "objects": ["GY-2"]})
        self.assertTrue(res.ok, res.summary)
        self.resolve(game)

        self.assertEqual("exile", engine.state.cards[gy_first.object_id].zone)
        chosen = engine.state.cards[gy_second.object_id]
        self.assertEqual("battlefield", chosen.zone)
        self.assertEqual("A", chosen.controller)
        self.assertEqual(1, chosen.counters.get("finality", 0))
        self.assertIn("Haste", engine._effective_card_data(chosen).get("keywords", ()))
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )
