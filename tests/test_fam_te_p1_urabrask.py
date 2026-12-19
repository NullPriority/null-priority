"""Focused compiler, guard, live E2E, and replay tests for Urabrask, Heretic Praetor (P1)."""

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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import opponent_upkeep_impulse_draw_replacement as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectP1UrabraskTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        pinned = CardDatabase(PINNED_DB)
        try:
            rec = pinned.lookup("Urabrask, Heretic Praetor", fuzzy=False)
            extra = Path(cls.temporary.name) / "urabrask.json"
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
        path = Path(cls.temporary.name) / "fam-te-p1-urabrask.sqlite3"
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

    def test_urabrask_compiles_exact_and_binds_strictly(self):
        record = self.db.lookup("Urabrask, Heretic Praetor", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(
            n for n in ir.faces[0].nodes
            if n.event == "step.begin" and n.event_condition == rules.CONDITION
        )
        self.assertEqual(rules.TEMPLATE, node.template_id)
        self.assertEqual((rules.instruction(),), node.effects)
        self.assertTrue(set(rules.DEPENDENCIES).issubset(node.capability_dependencies))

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

    def test_urabrask_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        good = SimpleNamespace(
            ability_id="trigger:front:n3",
            event="step.begin",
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
        for mut in (
            {"event": "step.end"},
            {"active_zone": "hand"},
            {"target_schema": {"count": 1}},
            {"trigger_limit": {"per_turn": 1}},
            {"event_condition": {"all": [{"field": "step", "op": "eq", "value": "upkeep"}]}},
        ):
            with self.subTest(mut=mut), self.assertRaises(ValueError):
                rules.program_dependencies(SimpleNamespace(**{**good.__dict__, **mut}))

    def test_urabrask_replaces_opponent_next_draw_with_impulse_exile_and_replays(self):
        record = self.db.lookup("Urabrask, Heretic Praetor", fuzzy=False)
        game = self.session(20261821)
        engine = game.engine
        register_generated_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        urabrask = self.add(engine, "Urabrask, Heretic Praetor", seat="A", zone="battlefield", ref="URABRASK")
        prog = next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == "step.begin" and p.event_condition == rules.CONDITION
        )
        self.assertTrue(engine.semantic_program_is_current_trusted(prog))

        # Tampered event targeting controller instead of opponent must fail closed.
        bad_item = StackItem(
            stack_id="stack-ur-bad", ref="STACK-UR-BAD", kind="triggered_ability", controller="A",
            label="Bad Urabrask", source_object_id=urabrask.object_id, semantic_key=prog.key,
            context={"event": "step.begin", "step": "upkeep", "player": "A"},
        )
        with self.assertRaises(GameRuleError):
            bind_ability_resolution_ordinals(engine, bad_item, list(prog.effects))

        # Controller A's upkeep must NOT trigger the opponent-upkeep replacement ability.
        self.prepare(game, active="A")
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.stack.clear()
        engine.state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
        engine._enter_step()
        engine.pump()
        self.assertFalse(any(i.semantic_key == prog.key for i in engine.state.stack))

        # Opponent B's upkeep triggers the replacement ability.
        self.prepare(game, active="B")
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.stack.clear()
        top1_id = engine.state.players["B"].zones["library"][-1]
        top2_id = engine.state.players["B"].zones["library"][-2]
        hand_before = list(engine.state.players["B"].zones["hand"])

        engine.state.phase_index = TURN_STEPS.index(("beginning", "upkeep"))
        engine._enter_step()
        engine.pump()
        triggers = [i for i in engine.state.stack if i.semantic_key == prog.key]
        self.assertEqual(1, len(triggers))
        self.checkpoint(game)
        self.resolve(game)

        # Replay hash matches with the scheduled draw replacement committed in continuous_effects.
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

        # First draw is replaced: top1 is exiled with play-this-turn access for B, hand unchanged.
        engine._begin_draw_sequence("B", 1, reason="test first draw")
        self.assertEqual("exile", engine.state.cards[top1_id].zone)
        self.assertEqual(hand_before, list(engine.state.players["B"].zones["hand"]))
        self.assertTrue(
            engine.state.cards[top1_id].object_id in engine.state.players["B"].zones["exile"]
            or any(card.object_id == top1_id and card.zone == "exile" for card in engine.state.cards.values())
        )
        perm = engine.state.cards[top1_id].annotations.get("temporary_play_permission")
        self.assertIsNotNone(perm)
        self.assertEqual("B", perm.get("player"))
        self.assertEqual("until_end_of_turn", perm.get("duration"))

        # Second draw is NOT replaced: top2 goes to B's hand normally.
        engine._begin_draw_sequence("B", 1, reason="test second draw")
        self.assertEqual("hand", engine.state.cards[top2_id].zone)
        self.assertIn(top2_id, engine.state.players["B"].zones["hand"])
