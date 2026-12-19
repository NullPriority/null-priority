"""Focused compiler, guard, behavioral, and replay tests for Batch 3 Wave 6."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_return_subtype_draw import (
    DEPENDENCIES as GY_DRAW_DEPS,
    OWN_CREATURE_TARGET,
    ReturnGraveyardCardSubtypeDrawIntent,
    commit_graveyard_return_subtype_draw,
    graveyard_return_subtype_draw_effect,
    graveyard_return_subtype_draw_node_capabilities,
    validate_graveyard_return_subtype_draw,
)
from quorune.rules.half_life_kicked_gain import (
    DEPENDENCIES as HALF_GAIN_DEPS,
    TARGET_OPPONENT,
    apply_half_life_kicked_gain,
    half_life_kicked_gain_effect,
    half_life_kicked_gain_node_capabilities,
    validate_half_life_kicked_gain,
)
from quorune.rules.query_counter_placement import (
    QUERY_COUNTER_OP,
    apply_query_counter_placement,
    query_toughness_counter_placement_effect,
    validate_query_counter_placement,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave6Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w6.sqlite3"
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

    def _assert_exact_closed_bound(self, name: str):
        record = self.pinned_db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, (name, ir.material_residuals))
        self.assertEqual((), ir.material_residuals, name)
        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
        self.assertEqual([], program.trust_closure.get("blockers"), name)
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"), name)
        return record, ir, program

    def test_all_three_wave6_cards_and_chishiro_compile_exact_and_bind(self):
        # 1. Cemetery Recruitment
        _, cem_ir, _ = self._assert_exact_closed_bound("Cemetery Recruitment")
        cem_node = cem_ir.faces[0].nodes[0]
        self.assertEqual("resolve", cem_node.event)
        self.assertEqual((graveyard_return_subtype_draw_effect("zombie"),), cem_node.effects)
        self.assertEqual(OWN_CREATURE_TARGET, cem_node.target_schema)
        for cap in GY_DRAW_DEPS:
            self.assertIn(cap, cem_node.capability_dependencies)

        # 2. Canopy Gargantuan (+ Chishiro regression check)
        _, canopy_ir, _ = self._assert_exact_closed_bound("Canopy Gargantuan")
        step_node = canopy_ir.faces[0].nodes[1]
        self.assertEqual("step.begin", step_node.event)
        self.assertEqual(QUERY_COUNTER_OP, step_node.effects[0]["op"])
        self.assertEqual(2, step_node.effects[0]["query_counter_placement"])
        self.assertEqual("toughness", step_node.effects[0]["per_object_characteristic"])
        self.assertTrue(step_node.effects[0]["exclude_source"])
        self._assert_exact_closed_bound("Chishiro, the Shattered Blade")

        # 3. Blood Tribute
        _, bt_ir, _ = self._assert_exact_closed_bound("Blood Tribute")
        resolve_node = bt_ir.faces[0].nodes[1]
        self.assertEqual("resolve", resolve_node.event)
        self.assertEqual((half_life_kicked_gain_effect(),), resolve_node.effects)
        self.assertEqual(TARGET_OPPONENT, resolve_node.target_schema)
        for cap in HALF_GAIN_DEPS:
            self.assertIn(cap, resolve_node.capability_dependencies)

    def test_wave6_guards_fail_closed(self):
        # Cemetery Recruitment guards
        gy_valid = graveyard_return_subtype_draw_effect("zombie")
        self.assertEqual("zombie", validate_graveyard_return_subtype_draw(gy_valid))
        with self.assertRaises(ValueError):
            validate_graveyard_return_subtype_draw({**gy_valid, "extra": 1})
        with self.assertRaises(ValueError):
            validate_graveyard_return_subtype_draw(gy_valid, materialized=True)
        with self.assertRaises(ValueError):
            graveyard_return_subtype_draw_effect("not_a_subtype")
        self.assertEqual((), graveyard_return_subtype_draw_node_capabilities(
            (gy_valid,), {**OWN_CREATURE_TARGET, "owner_relation": "any"},
            ("return-to-owner-hand", "cr-115-targets", "cr-121-drawing-a-card"),
        ))

        # Canopy Gargantuan guards
        q = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        c_valid = query_toughness_counter_placement_effect(q, counter="+1/+1", relation="controller", exclude_source=True)
        self.assertIsNone(validate_query_counter_placement(c_valid)[2])
        with self.assertRaises(ValueError):
            validate_query_counter_placement({**c_valid, "per_object_characteristic": "power"})
        with self.assertRaises(ValueError):
            validate_query_counter_placement({**c_valid, "amount": 1})
        with self.assertRaises(ValueError):
            validate_query_counter_placement({**c_valid, "exclude_source": "yes"})

        # Blood Tribute guards
        bt_valid = half_life_kicked_gain_effect()
        self.assertEqual(("$target.0", "$context.kicked"), validate_half_life_kicked_gain(bt_valid))
        with self.assertRaises(ValueError):
            validate_half_life_kicked_gain({**bt_valid, "amount": {"kind": "half_quantity", "schema_version": 1, "divisor": 2, "rounding": "down"}})
        with self.assertRaises(ValueError):
            validate_half_life_kicked_gain(bt_valid, materialized=True)
        with self.assertRaises(ValueError):
            validate_half_life_kicked_gain({**bt_valid, "player": "B", "cast_fact": "yes"}, materialized=True)
        self.assertEqual((), half_life_kicked_gain_node_capabilities(
            (bt_valid,), {**TARGET_OPPONENT, "player_relation": "any"},
            ("half-current-player-life-loss", "cr-119-life", "cr-115-targets", "fixed-cast-fact-condition"),
        ))

    def test_wave6_runtime_behaviors_and_replay(self):
        # 1. Cemetery Recruitment: matching subtype queues 1 draw; non-matching queues 0.
        game = self.session(7409931)
        engine = game.engine
        bear = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-BEAR")
        human = self.add(engine, "Generic Bound Body", seat="A", zone="graveyard", ref="GY-HUMAN")

        no_draw = commit_graveyard_return_subtype_draw(
            engine,
            ReturnGraveyardCardSubtypeDrawIntent(
                actor="A", object_ref=bear.ref, reason="Cemetery Recruitment", draw_if_subtype="human",
            ),
        )
        self.assertEqual("hand", bear.zone)
        self.assertEqual((), no_draw.effects)

        with_draw = commit_graveyard_return_subtype_draw(
            engine,
            ReturnGraveyardCardSubtypeDrawIntent(
                actor="A", object_ref=human.ref, reason="Cemetery Recruitment", draw_if_subtype="human",
            ),
        )
        self.assertEqual("hand", human.zone)
        self.assertEqual(1, len(with_draw.effects))
        self.assertEqual("draw", with_draw.effects[0]["op"])
        self.assertEqual(1, with_draw.effects[0]["count"])

        # 2. Canopy Gargantuan: puts counters equal to toughness on OTHER controlled creatures only.
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="BF-SRC")
        ally = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="BF-ALLY")
        opp = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="BF-OPP")
        q = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        eff = {
            **query_toughness_counter_placement_effect(q, counter="+1/+1", relation="controller", exclude_source=True),
            "source": src.ref,
        }
        apply_query_counter_placement(
            engine, eff, actor="A", operation=QUERY_COUNTER_OP, reason="Canopy Gargantuan",
        )
        self.assertEqual(0, src.counters.get("+1/+1", 0))
        self.assertEqual(2, ally.counters.get("+1/+1", 0))
        self.assertEqual(0, opp.counters.get("+1/+1", 0))

        # 3. Blood Tribute: opponent loses ceil(life/2); kicked gains actual loss, unkicked gains 0.
        engine.state.players["B"].life = 39
        a_before = engine.state.players["A"].life
        loss_unkicked = apply_half_life_kicked_gain(
            engine, half_life_kicked_gain_effect(player="B", cast_fact=False),
            actor="A", reason="Blood Tribute",
        )
        self.assertEqual(20, loss_unkicked)
        self.assertEqual(19, engine.state.players["B"].life)
        self.assertEqual(a_before, engine.state.players["A"].life)

        loss_kicked = apply_half_life_kicked_gain(
            engine, half_life_kicked_gain_effect(player="B", cast_fact=True),
            actor="A", reason="Blood Tribute",
        )
        self.assertEqual(10, loss_kicked)
        self.assertEqual(9, engine.state.players["B"].life)
        self.assertEqual(a_before + 10, engine.state.players["A"].life)

        # Replay determinism check.
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
