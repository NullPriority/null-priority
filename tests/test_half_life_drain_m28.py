"""Focused compiler, guard, replacement, multiplayer, privacy, and replay tests for half-life drain."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from capability_registry_support import assert_card_exact_closed_bound
from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fractional_player_templates import (
    fixed_player_result_template,
    fractional_player_drain_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.life_effects import apply_life_loss
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement import ReplacementClass, ReplacementEffect
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fractional_player_result_shapes import (
    HALF_LIFE_DRAIN_DEPENDENCIES,
    HALF_LIFE_DRAIN_FIELD,
    HALF_LIFE_DRAIN_TARGET,
    HALF_LIFE_DRAIN_TEMPLATE,
    apply_half_life_drain,
    half_life_drain_effect,
    half_life_drain_node_capabilities,
    validate_half_life_drain,
)
from quorune.semantics import SemanticRegistry
from quorune.source_entry_cast_information import (
    PAID_COLOR_CONDITION_MECHANIC,
    PAID_TREASURE_CONDITION_MECHANIC,
    SOURCE_ENTRY_CAST_CAPABILITY,
    SOURCE_ENTRY_CAST_HAND_MECHANIC,
    SOURCE_ENTRY_CAST_MECHANIC,
)
from scripts.build_test_database import build_fixture_database

PINNED_DB = resolve_pinned_card_db()
EXACT_CLAUSE = (
    "Target opponent loses half their life, rounded up. "
    "You gain life equal to the life lost this way."
)
BASE_MECHANICS = ("half-current-player-life-loss", "cr-119-life", "cr-115-targets")


class HalfLifeDrainTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "half-life-drain.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures/bound-effect-program-cards.json"],
            path,
        )
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Bound",
            [
                DeckEntry("Generic Bound Commander", 1),
                DeckEntry("Generic Bound Body", 29),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    tearDownClass = native_database_teardown(database_attributes=("pinned_db", "db"))

    def test_exact_clause_and_nearby_unsupported_wording(self):
        template = fractional_player_drain_template(EXACT_CLAUSE)
        self.assertIsNotNone(template)
        self.assertEqual(HALF_LIFE_DRAIN_TEMPLATE, template.template_id)
        self.assertEqual((half_life_drain_effect(),), template.effects)
        self.assertEqual(HALF_LIFE_DRAIN_TARGET, template.target_schema)
        self.assertEqual(BASE_MECHANICS, template.mechanics)
        self.assertEqual(template, fixed_player_result_template(EXACT_CLAUSE))

        unsupported = (
            "Target opponent loses half their life, rounded down. You gain life equal to the life lost this way.",
            "Target player loses half their life, rounded up. You gain life equal to the life lost this way.",
            "Each opponent loses half their life, rounded up. You gain life equal to the life lost this way.",
            "Target opponent loses half their life, rounded up. You gain twice the life lost this way.",
            "Target opponent loses half their life, rounded up. Target player gains life equal to the life lost this way.",
            "Target opponent loses half their life, rounded up. You gain life equal to half the life lost this way.",
            "Target opponent loses half their life, rounded up. You gain life equal to the life lost this way",
            "Target opponent loses half their life, rounded up. You gain life equal to the life lost this way. Draw a card.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(fractional_player_drain_template(text))
                self.assertIsNone(fixed_player_result_template(text))

    def test_pinned_card_compiles_exact_and_binds(self):
        record = self.pinned_db.lookup("Shard of the Nightbringer", fuzzy=False)
        _, ir, _ = assert_card_exact_closed_bound(
            self,
            self.pinned_db,
            self.registry,
            record,
            compile_card_fn=compile_oracle_card,
            compile_program_fn=compile_best_available_card_program,
            semantic_registry_cls=SemanticRegistry,
            bind_runtime_fn=bind_card_program_runtime,
            assert_empty_residuals=True,
            include_name_in_msg=True,
        )
        node = ir.faces[0].nodes[1]
        self.assertEqual("permanent.enter.self", node.event)
        self.assertEqual(HALF_LIFE_DRAIN_TEMPLATE, node.template_id)
        self.assertEqual((half_life_drain_effect(),), node.effects)
        self.assertEqual(HALF_LIFE_DRAIN_TARGET, node.target_schema)
        for cap in (*HALF_LIFE_DRAIN_DEPENDENCIES, SOURCE_ENTRY_CAST_CAPABILITY):
            self.assertIn(cap, node.capability_dependencies)

    def test_validator_and_capability_guards_fail_closed(self):
        valid = half_life_drain_effect()
        self.assertEqual("$target.0", validate_half_life_drain(valid))
        self.assertEqual("B", validate_half_life_drain(half_life_drain_effect(player="B"), materialized=True))
        self.assertEqual(
            HALF_LIFE_DRAIN_DEPENDENCIES,
            half_life_drain_node_capabilities((valid,), HALF_LIFE_DRAIN_TARGET, BASE_MECHANICS),
        )
        self.assertEqual(
            (*HALF_LIFE_DRAIN_DEPENDENCIES, SOURCE_ENTRY_CAST_CAPABILITY, "trigger.effect.fixed_event"),
            half_life_drain_node_capabilities(
                (valid,), HALF_LIFE_DRAIN_TARGET, (*BASE_MECHANICS, SOURCE_ENTRY_CAST_MECHANIC),
            ),
        )

        bad_effects = (
            {**valid, "amount": {"kind": "half_quantity", "schema_version": 1, "divisor": 2, "rounding": "down"}},
            {**valid, "op": "life"},
            {**valid, HALF_LIFE_DRAIN_FIELD: {"schema_version": 2}},
            {**valid, "unexpected": True},
        )
        for bad in bad_effects:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_half_life_drain(bad)
        with self.assertRaises(ValueError):
            validate_half_life_drain(valid, materialized=True)
        with self.assertRaises(ValueError):
            validate_half_life_drain(half_life_drain_effect(player="B"), materialized=False)

        self.assertEqual(
            (),
            half_life_drain_node_capabilities(
                (valid,), {**HALF_LIFE_DRAIN_TARGET, "player_relation": "any"}, BASE_MECHANICS,
            ),
        )
        self.assertEqual(
            (),
            half_life_drain_node_capabilities((valid,), HALF_LIFE_DRAIN_TARGET, BASE_MECHANICS[:-1]),
        )
        for unsupported_mech in (
            SOURCE_ENTRY_CAST_HAND_MECHANIC,
            PAID_COLOR_CONDITION_MECHANIC,
            PAID_TREASURE_CONDITION_MECHANIC,
        ):
            self.assertEqual(
                (),
                half_life_drain_node_capabilities(
                    (valid,), HALF_LIFE_DRAIN_TARGET, (*BASE_MECHANICS, unsupported_mech),
                ),
            )

    def test_odd_life_rounding_zero_loss_rollback_privacy_and_replay(self):
        game = self.session(7409932)
        engine = game.engine

        # Reject invalid self-drain, inactive seat, and malformed effect without mutating state.
        from quorune.record import authoritative_state_hash
        for bad_player in ("A", "MISSING", "$target.0"):
            before_hash = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                apply_half_life_drain(
                    engine, half_life_drain_effect(player=bad_player), actor="A", reason="half-life-drain",
                )
            self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Odd life total: 39 -> lose ceil(39/2) = 20 -> 19; actor gains 20.
        engine.state.players["B"].life = 39
        a_start = engine.state.players["A"].life
        c_seat = next((s for s in engine.active_seats if s not in {"A", "B"}), None)
        c_start = engine.state.players[c_seat].life if c_seat is not None else None
        log_start = len(engine.state.events)

        loss = apply_life_loss(
            engine,
            half_life_drain_effect(player="B"),
            actor="A",
            operation="lose_life",
            reason="half-life-drain",
        )
        self.assertEqual(20, loss)
        self.assertEqual(19, engine.state.players["B"].life)
        self.assertEqual(a_start + 20, engine.state.players["A"].life)
        if c_seat is not None:
            self.assertEqual(c_start, engine.state.players[c_seat].life)

        # Privacy check: new effect.life entries expose only public life deltas/fractions.
        new_entries = [entry for entry in engine.state.events[log_start:] if entry.code == "effect.life"]
        self.assertEqual(2, len(new_entries))
        hidden_keys = {"hand", "library", "object_id", "card_uids", "hidden_cards"}
        for entry in new_entries:
            self.assertTrue(hidden_keys.isdisjoint(entry.details))

        # Life total 1 -> lose ceil(1/2) = 1 -> 0; actor gains 1.
        engine.state.players["B"].life = 1
        a_mid = engine.state.players["A"].life
        loss_one = apply_half_life_drain(
            engine, half_life_drain_effect(player="B"), actor="A", reason="half-life-drain",
        )
        self.assertEqual(1, loss_one)
        self.assertEqual(0, engine.state.players["B"].life)
        self.assertEqual(a_mid + 1, engine.state.players["A"].life)

        # Life total 0 -> lose 0 -> no gain event emitted.
        log_zero = len(engine.state.events)
        loss_zero = apply_half_life_drain(
            engine, half_life_drain_effect(player="B"), actor="A", reason="half-life-drain",
        )
        self.assertEqual(0, loss_zero)
        self.assertEqual(a_mid + 1, engine.state.players["A"].life)
        zero_entries = [entry for entry in engine.state.events[log_zero:] if entry.code == "effect.life"]
        self.assertEqual(1, len(zero_entries))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )

    def test_gain_matches_actual_loss_under_replacement_effects(self):
        game = self.session(7409933)
        engine = game.engine

        # Replacement reduces opponent's life loss to 7; controller gains exactly 7 (not 20).
        cap_loss = ReplacementEffect(
            effect_id="test:cap-loss-to-7",
            source_id="test:loss-shield",
            event_kind="life.change",
            replacement_class=ReplacementClass.OTHER,
            conditions={"direction": "loss"},
            operations=({"op": "set", "field": "amount", "value": 7},),
        )
        engine.state.players["B"].life = 39
        a_before = engine.state.players["A"].life
        with patch(
            "quorune.effect_runtime.life_effects.collect_life_change_replacement_effects",
            return_value=(cap_loss,),
        ):
            reduced = apply_half_life_drain(
                engine, half_life_drain_effect(player="B"), actor="A", reason="half-life-drain",
            )
        self.assertEqual(7, reduced)
        self.assertEqual(32, engine.state.players["B"].life)
        self.assertEqual(a_before + 7, engine.state.players["A"].life)

        # Replacement prevents all life loss; controller gains 0.
        prevent_loss = ReplacementEffect(
            effect_id="test:prevent-loss",
            source_id="test:loss-prevent",
            event_kind="life.change",
            replacement_class=ReplacementClass.OTHER,
            conditions={"direction": "loss"},
            operations=({"op": "set", "field": "amount", "value": 0},),
        )
        engine.state.players["B"].life = 39
        a_after_reduced = engine.state.players["A"].life
        with patch(
            "quorune.effect_runtime.life_effects.collect_life_change_replacement_effects",
            return_value=(prevent_loss,),
        ):
            prevented = apply_half_life_drain(
                engine, half_life_drain_effect(player="B"), actor="A", reason="half-life-drain",
            )
        self.assertEqual(0, prevented)
        self.assertEqual(39, engine.state.players["B"].life)
        self.assertEqual(a_after_reduced, engine.state.players["A"].life)


if __name__ == "__main__":
    unittest.main()
