"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 5 (Doctor Doom, Unrivaled)."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import assert_b10_compiles_exact_strict, setup_bound_effect_program_cls
from quorune.record import authoritative_state_hash
from quorune.rules.activated_draw_loss_empty_library_win import (
    DEPENDENCIES as EMPTY_WIN_DEPS,
    MECHANICS as EMPTY_WIN_MECHANICS,
    TEMPLATE as EMPTY_WIN_TEMPLATE,
    draw_loss_empty_library_win_effects,
    node_capabilities as empty_win_node_capabilities,
    program_dependencies as empty_win_program_dependencies,
)
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


class Batch10Wave5Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_effect_program_cls(cls, "b10-w5.sqlite3", PINNED_DB)

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def test_doctor_doom_unrivaled_compiles_exact_and_binds_strictly(self):
        assert_b10_compiles_exact_strict(self, self.pinned_db.lookup("Doctor Doom, Unrivaled", fuzzy=False))

    def test_activated_draw_loss_empty_library_win_guards_fail_closed(self):
        effects = draw_loss_empty_library_win_effects(draw_count=1, life_loss=1)
        self.assertEqual(
            EMPTY_WIN_DEPS,
            empty_win_node_capabilities(effects, None, EMPTY_WIN_MECHANICS),
        )
        self.assertEqual(
            (),
            empty_win_node_capabilities(effects, {"zones": ["player"], "count": 1}, EMPTY_WIN_MECHANICS),
        )
        self.assertEqual(
            (),
            empty_win_node_capabilities(effects[:2], None, EMPTY_WIN_MECHANICS),
        )
        for bad in ({"draw_count": 0}, {"draw_count": 8}, {"life_loss": 0}, {"life_loss": 11}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                draw_loss_empty_library_win_effects(**bad)

        valid_program = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=EMPTY_WIN_MECHANICS,
            provenance={"template_id": EMPTY_WIN_TEMPLATE},
            event="activate",
            active_zone="battlefield",
            event_condition=None,
            trigger_limit=None,
        )
        self.assertEqual(EMPTY_WIN_DEPS, empty_win_program_dependencies(valid_program))
        for bad_prog in (
            {"event": "resolve"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "step", "op": "eq", "value": "upkeep"}},
            {"trigger_limit": {"kind": "once_each_turn"}},
        ):
            with self.subTest(bad_prog=bad_prog), self.assertRaises(ValueError):
                empty_win_program_dependencies(SimpleNamespace(**{**valid_program.__dict__, **bad_prog}))

    def test_doctor_doom_effect_sequence_atomic_cr104_2b_and_replay(self):
        game = self.session(20261051)
        engine = game.engine
        draw_eff, life_eff, win_eff = draw_loss_empty_library_win_effects(draw_count=1, life_loss=1)
        self.assertEqual(("draw", "lose_life", "apply_if_public_condition"), (draw_eff["op"], life_eff["op"], win_eff["op"]))
        self.assertEqual("controller_library_empty", win_eff["condition"]["fact"])
        self.assertEqual([{"op": "win_game", "player": "$controller"}], win_eff["effects"])
        # Note CR 104.2b: sequence completes draw -> lose 1 life -> conditional win_game
        # before SBAs are checked, so 0 life or empty-library draw does not prevent winning.
        self.assertEqual(["cr-121-drawing-a-card", "cr-119-life"], win_eff["prefix_mechanic_ids"])
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
