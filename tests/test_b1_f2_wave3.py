"""Focused compiler, guard, behavioral, and replay tests for F2 Wave 3."""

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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.objects_stack_and_tokens import _apply_modify_stats_until_end_of_turn
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_selection_capability_shapes import (
    FIXED_LIBRARY_SELECTION_CAPABILITY,
    REVEALED_TOP_HAND_OPPONENT_LIFE_CAPABILITY,
    SADDLED_TOP_HAND_BRANCH_FIELD,
    _fixed_hand_and_top_capabilities,
    revealed_top_hand_life_effect,
    revealed_top_hand_opponent_life_effect,
    validate_revealed_top_hand_life,
)
from quorune.rules.turned_face_up_pump import (
    TURNED_FACE_UP_PUMP_CAPABILITIES,
    TURNED_FACE_UP_PUMP_FIELD,
    TURNED_FACE_UP_PUMP_MECHANIC,
    bind_turned_face_up_pump,
    turned_face_up_pump_effect,
    turned_face_up_pump_node_capabilities,
    validate_turned_face_up_pump,
)
from quorune.saddle import SADDLED_ATTACK_FIELD
from quorune.semantic_runtime.stack_effect_binding import _bind_event_resolution_results
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class F2Wave3Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "f2-wave3.sqlite3"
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

    def _assert_card_exact_and_closed(self, name: str):
        record = self.pinned_db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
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
        return ir

    def test_trail_of_mystery_compiles_exact_and_binds_strictly(self):
        ir = self._assert_card_exact_and_closed("Trail of Mystery")
        _, face_up_node = ir.faces[0].nodes
        self.assertEqual("permanent.turned_face_up", face_up_node.event)
        self.assertEqual((turned_face_up_pump_effect(2, 2),), face_up_node.effects)
        self.assertEqual(
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            face_up_node.event_condition,
        )
        for cap in TURNED_FACE_UP_PUMP_CAPABILITIES:
            self.assertIn(cap, face_up_node.capability_dependencies)

    def test_trail_of_mystery_guards_reject_malformed_and_stale_incarnations(self):
        effect = turned_face_up_pump_effect(2, 2)
        self.assertEqual((2, 2), validate_turned_face_up_pump(effect))
        self.assertEqual(
            TURNED_FACE_UP_PUMP_CAPABILITIES,
            turned_face_up_pump_node_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=(TURNED_FACE_UP_PUMP_MECHANIC,),
            ),
        )
        self.assertEqual((), turned_face_up_pump_node_capabilities(
            effects=(effect,), target_schema={"zones": ["battlefield"]}, mechanic_ids=(TURNED_FACE_UP_PUMP_MECHANIC,),
        ))
        self.assertEqual((), turned_face_up_pump_node_capabilities(
            effects=(effect,), target_schema=None, mechanic_ids=(),
        ))
        for bad in (
            {**effect, "power": 0, "toughness": 0},
            {**effect, "power": True},
            {**effect, "card": "$source.zone_object"},
            {**effect, TURNED_FACE_UP_PUMP_FIELD: True},
            {**effect, "target_condition": {"queries_any": []}},
            {**effect, "extra": 1},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_turned_face_up_pump(bad)

        live = SimpleNamespace(
            zone="battlefield", phased_out=False, ref="MORPH-1",
            object_id="obj-1", logical_object_id="log-1",
        )
        host = SimpleNamespace(state=SimpleNamespace(cards={"obj-1": live}))
        bound = bind_turned_face_up_pump(
            host,
            SimpleNamespace(context={"card": "MORPH-1", "object_id": "obj-1", "logical_object_id": "log-1"}),
            effect,
        )
        self.assertEqual("MORPH-1", bound["card"])
        self.assertNotIn(TURNED_FACE_UP_PUMP_FIELD, bound)

        # Blinked (new logical_object_id), phased out, or departed => clean no-op (CR 400.7).
        for stale_ctx in (
            {"card": "MORPH-1", "object_id": "obj-1", "logical_object_id": "log-old"},
            {"card": "MORPH-1", "object_id": "missing", "logical_object_id": "log-1"},
        ):
            self.assertIsNone(bind_turned_face_up_pump(host, SimpleNamespace(context=stale_ctx), effect))
        phased = SimpleNamespace(
            zone="battlefield", phased_out=True, ref="MORPH-1",
            object_id="obj-1", logical_object_id="log-1",
        )
        self.assertIsNone(bind_turned_face_up_pump(
            SimpleNamespace(state=SimpleNamespace(cards={"obj-1": phased})),
            SimpleNamespace(context={"card": "MORPH-1", "object_id": "obj-1", "logical_object_id": "log-1"}),
            effect,
        ))
        with self.assertRaises(ValueError):
            bind_turned_face_up_pump(host, SimpleNamespace(context={"card": "MORPH-1"}), effect)

    def test_trail_of_mystery_runtime_pumps_creatures_skips_noncreatures_and_replays(self):
        game = self.session(7039911)
        engine = game.engine
        creature = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="PERM-C")
        land = self.add(engine, "Generic Bound Plains", seat="A", zone="battlefield", ref="PERM-L")
        effect = turned_face_up_pump_effect(2, 2)

        before_c_pt = (
            int(engine._effective_card_data(creature)["power"]),
            int(engine._effective_card_data(creature)["toughness"]),
        )
        bound_c = bind_turned_face_up_pump(
            engine,
            SimpleNamespace(context={
                "card": creature.ref,
                "object_id": creature.object_id,
                "logical_object_id": creature.logical_object_id,
            }),
            effect,
        )
        _apply_modify_stats_until_end_of_turn(
            engine, bound_c, actor="A",
            operation="modify_stats_until_end_of_turn",
            reason="Trail of Mystery",
        )
        after_c_pt = (
            int(engine._effective_card_data(creature)["power"]),
            int(engine._effective_card_data(creature)["toughness"]),
        )
        self.assertEqual((before_c_pt[0] + 2, before_c_pt[1] + 2), after_c_pt)

        # Noncreature permanent turned face up receives no pump (target_condition fails).
        bound_l = bind_turned_face_up_pump(
            engine,
            SimpleNamespace(context={
                "card": land.ref,
                "object_id": land.object_id,
                "logical_object_id": land.logical_object_id,
            }),
            effect,
        )
        _apply_modify_stats_until_end_of_turn(
            engine, bound_l, actor="A",
            operation="modify_stats_until_end_of_turn",
            reason="Trail of Mystery",
        )
        self.assertFalse(land.annotations.get("until_end_of_turn"))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_caustic_bronco_compiles_exact_and_binds_strictly(self):
        ir = self._assert_card_exact_and_closed("Caustic Bronco")
        attack_node = ir.faces[0].nodes[0]
        self.assertEqual("creature.attacks", attack_node.event)
        self.assertEqual(
            (revealed_top_hand_life_effect(saddled_opponent_branch=True),),
            attack_node.effects,
        )
        for cap in (
            FIXED_LIBRARY_SELECTION_CAPABILITY,
            REVEALED_TOP_HAND_OPPONENT_LIFE_CAPABILITY,
            "life.change.effect",
            "trigger.combat.source_attacks_while_saddled",
        ):
            self.assertIn(cap, attack_node.capability_dependencies)

    def test_caustic_bronco_guards_and_saddled_branch_binding(self):
        effect = revealed_top_hand_life_effect(saddled_opponent_branch=True)
        # Default validator rejects the saddled marker; opt-in validator accepts exact int 1 only.
        with self.assertRaises(ValueError):
            validate_revealed_top_hand_life(effect)
        validate_revealed_top_hand_life(effect, allow_saddled_branch=True)
        self.assertEqual(
            (
                FIXED_LIBRARY_SELECTION_CAPABILITY,
                REVEALED_TOP_HAND_OPPONENT_LIFE_CAPABILITY,
                "life.change.effect",
                "trigger.combat.source_attacks_while_saddled",
            ),
            _fixed_hand_and_top_capabilities(effect),
        )
        for bad in (
            {**effect, SADDLED_TOP_HAND_BRANCH_FIELD: True},
            {**effect, SADDLED_TOP_HAND_BRANCH_FIELD: 2},
            {**effect, "extra": 1},
        ):
            with self.subTest(bad=bad):
                self.assertEqual((), _fixed_hand_and_top_capabilities(bad))

        # Un-saddled live source => controller loses mana value.
        unsaddled_card = SimpleNamespace(
            zone="battlefield", phased_out=False, logical_object_id="log-1",
            annotations={},
        )
        saddled_card = SimpleNamespace(
            zone="battlefield", phased_out=False, logical_object_id="log-1",
            annotations={"until_end_of_turn": {"saddled": True}},
        )
        phased_card = SimpleNamespace(
            zone="battlefield", phased_out=True, logical_object_id="log-1",
            annotations={},
        )

        # Live unsaddled => controller loses mana value.
        _, bound_unsaddled = _bind_event_resolution_results(
            SimpleNamespace(state=SimpleNamespace(cards={"obj-1": unsaddled_card})),
            SimpleNamespace(
                kind="triggered_ability", controller="A", semantic_key=None,
                source_object_id="obj-1", source_logical_object_id="log-1",
                context={},
            ),
            effect,
        )
        self.assertEqual(revealed_top_hand_life_effect(), bound_unsaddled)

        # Live saddled => each opponent loses mana value.
        _, bound_saddled = _bind_event_resolution_results(
            SimpleNamespace(state=SimpleNamespace(cards={"obj-1": saddled_card})),
            SimpleNamespace(
                kind="triggered_ability", controller="A", semantic_key=None,
                source_object_id="obj-1", source_logical_object_id="log-1",
                context={SADDLED_ATTACK_FIELD: True},
            ),
            effect,
        )
        self.assertEqual(
            revealed_top_hand_opponent_life_effect("lose_life_each_opponent"),
            bound_saddled,
        )

        # Departed or phased-out source uses LKI from attack context.
        for cards, ctx, expected in (
            ({}, {SADDLED_ATTACK_FIELD: True}, revealed_top_hand_opponent_life_effect("lose_life_each_opponent")),
            ({}, {}, revealed_top_hand_life_effect()),
            ({"obj-1": phased_card}, {SADDLED_ATTACK_FIELD: True}, revealed_top_hand_opponent_life_effect("lose_life_each_opponent")),
        ):
            with self.subTest(cards=cards, ctx=ctx):
                _, bound_lki = _bind_event_resolution_results(
                    SimpleNamespace(state=SimpleNamespace(cards=cards)),
                    SimpleNamespace(
                        kind="triggered_ability", controller="A", semantic_key=None,
                        source_object_id="obj-1", source_logical_object_id="log-1",
                        context=ctx,
                    ),
                    effect,
                )
                self.assertEqual(expected, bound_lki)
