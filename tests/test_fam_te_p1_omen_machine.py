"""Focused compiler, guard, live E2E, and replay tests for Omen Machine (P1)."""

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
from quorune.rules import draw_step_exile_land_or_free_cast as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.stack_resolution import bind_ability_resolution_ordinals
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectP1OmenMachineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        pinned = CardDatabase(PINNED_DB)
        try:
            rec = pinned.lookup("Omen Machine", fuzzy=False)
            extra = Path(cls.temporary.name) / "omen-machine.json"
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
        path = Path(cls.temporary.name) / "fam-te-p1-omen-machine.sqlite3"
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

    def test_omen_machine_compiles_exact_and_binds_strictly(self):
        record = self.db.lookup("Omen Machine", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "step.begin")
        self.assertEqual(rules.TEMPLATE, node.template_id)
        self.assertEqual((rules.instruction(),), node.effects)
        self.assertEqual(rules.CONDITION, node.event_condition)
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

    def test_omen_machine_dependencies_fail_closed(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        good = SimpleNamespace(
            ability_id="trigger:front:n2",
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

    def test_omen_machine_puts_land_to_bf_casts_nonland_free_and_replays(self):
        record = self.db.lookup("Omen Machine", fuzzy=False)
        game = self.session(20261411)
        engine = game.engine
        register_generated_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        machine = self.add(engine, "Omen Machine", seat="A", zone="battlefield", ref="OMEN")
        land_top = self.add(engine, "Generic Bound Plains", seat="B", zone="library", ref="B-LAND")
        body_top = self.add(engine, "Generic Bound Body", seat="A", zone="library", ref="A-BODY")
        prog = next(
            p for p in engine.semantics.programs_for_oracle(record.oracle_id)
            if p.event == "step.begin"
        )
        self.assertTrue(engine.semantic_program_is_current_trusted(prog))

        bad_item = StackItem(
            stack_id="stack-om-bad", ref="STACK-OM-BAD", kind="triggered_ability", controller="A",
            label="Bad OM", source_object_id=machine.object_id, semantic_key=prog.key,
            context={"event": "step.begin", "step": "upkeep", "player": "B"},
        )
        with self.assertRaises(GameRuleError):
            bind_ability_resolution_ordinals(engine, bad_item, list(prog.effects))

        def enter_draw_step(seat: str) -> None:
            self.prepare(game, active=seat)
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine.state.stack.clear()
            engine.state.phase_index = TURN_STEPS.index(("beginning", "draw"))
            engine._enter_step()
            engine.pump()

        # Opponent B's draw step with a Plains on top: exiled then put onto the battlefield under B.
        b_hand_before = list(engine.state.players["B"].zones["hand"])
        enter_draw_step("B")
        triggers = [i for i in engine.state.stack if i.source_object_id == machine.object_id]
        self.assertEqual(1, len(triggers))
        self.checkpoint(game)
        self.resolve(game)
        self.assertEqual("battlefield", engine.state.cards[land_top.object_id].zone)
        self.assertEqual("B", engine.state.cards[land_top.object_id].controller)
        self.assertEqual(b_hand_before, list(engine.state.players["B"].zones["hand"]))
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

        # Controller A's draw step with a creature on top: exiled then cast free onto the stack under A.
        a_hand_before = list(engine.state.players["A"].zones["hand"])
        enter_draw_step("A")
        triggers = [i for i in engine.state.stack if i.source_object_id == machine.object_id]
        self.assertEqual(1, len(triggers))
        self.checkpoint(game)
        self.resolve(game)
        self.assertEqual("battlefield", engine.state.cards[body_top.object_id].zone)
        self.assertEqual("A", engine.state.cards[body_top.object_id].controller)
        self.assertEqual(a_hand_before, list(engine.state.players["A"].zones["hand"]))
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )
