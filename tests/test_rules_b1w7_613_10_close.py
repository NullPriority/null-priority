"""CR 613.10 delegation and replay tests for match outcome and damage result replacements (Rules B1-w7)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_capability_shapes import CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER
from quorune.rules.match_outcome_restrictions import (
    MatchOutcomeRestrictions,
    current_match_outcome_restrictions,
)
from quorune.semantic_runtime import damage_results as damage_results_module
from quorune.semantic_runtime.damage_results import collect_damage_result_replacement_effects
from quorune.semantic_runtime.player_target_protection import evaluate_player_continuous_effects
from quorune.turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection
from scripts.build_test_database import build_fixture_database


def _minimal_host(
    seats: tuple[str, ...],
    *,
    active_seats: tuple[str, ...] | None = None,
    continuous_effects=(),
    format_name: str = "commander",
    giant_teams: dict[str, str] | None = None,
):
    active = tuple(seats if active_seats is None else active_seats)
    config = (
        SimpleNamespace(format_name=format_name, giant_teams=dict(giant_teams))
        if giant_teams is not None
        else SimpleNamespace(format_name=format_name)
    )
    return SimpleNamespace(
        state=SimpleNamespace(
            config=config,
            players={seat: SimpleNamespace() for seat in seats},
            continuous_effects=list(continuous_effects),
        ),
        active_seats=active,
        semantics=None,
        _semantic_event_sources=lambda *, zones=None: (),
        semantic_program_is_current_trusted=lambda _program: True,
    )


class Cr613_10DelegationUnitTests(unittest.TestCase):
    def test_match_outcome_restrictions_delegates_to_evaluator_for_active_and_departed(self):
        host = _minimal_host(
            ("A", "B", "C", "D"),
            active_seats=("B", "C", "D"),
            continuous_effects=[
                ResolvedTurnMatchOutcomeProtection("OP-A", "SRC-A", 12, "A"),
            ],
        )
        with patch(
            "quorune.rules.match_outcome_restrictions.evaluate_player_continuous_effects",
            wraps=evaluate_player_continuous_effects,
        ) as spy:
            rules = current_match_outcome_restrictions(host)

        self.assertEqual(
            MatchOutcomeRestrictions(loss_prohibited=frozenset(), win_prohibited=frozenset("BCD")),
            rules,
        )
        called_seats = [call.args[1] for call in spy.call_args_list]
        self.assertEqual(["A", "B", "C", "D"], called_seats)
        for call in spy.call_args_list:
            self.assertFalse(call.kwargs["include_keywords"])
            self.assertFalse(call.kwargs["include_protection"])

    def test_match_outcome_restrictions_no_game_outcome_via_evaluator(self):
        host = _minimal_host(
            ("A", "B", "C", "D"),
            continuous_effects=[
                ResolvedAllPlayerTurnRule("PR-1", "SRC-1", 5, AllPlayerTurnRule.NO_GAME_OUTCOME),
                ResolvedTurnMatchOutcomeProtection("OP-A", "SRC-A", 10, "A"),
            ],
        )
        with patch(
            "quorune.rules.match_outcome_restrictions.evaluate_player_continuous_effects",
            wraps=evaluate_player_continuous_effects,
        ) as spy:
            rules = current_match_outcome_restrictions(host)

        self.assertEqual(
            MatchOutcomeRestrictions(loss_prohibited=frozenset("ABCD"), win_prohibited=frozenset("ABCD")),
            rules,
        )
        self.assertGreaterEqual(spy.call_count, 1)

    def test_match_outcome_restrictions_thg_team_protection_via_evaluator(self):
        host = _minimal_host(
            ("A", "B", "C", "D"),
            format_name="two_headed_giant",
            giant_teams={"A": "x", "B": "y", "C": "x", "D": "y"},
            continuous_effects=[
                ResolvedTurnMatchOutcomeProtection("OP-A", "SRC-A", 7, "A"),
            ],
        )
        rules = current_match_outcome_restrictions(host)
        self.assertEqual(frozenset("AC"), rules.loss_prohibited)
        self.assertEqual(frozenset("BD"), rules.win_prohibited)

    def test_damage_result_replacements_delegate_and_order_by_timestamp(self):
        op_late = ResolvedTurnMatchOutcomeProtection("OP-late", "SRC-B", 25, "B")
        op_early = ResolvedTurnMatchOutcomeProtection("OP-early", "SRC-C", 5, "C")
        op_departed = ResolvedTurnMatchOutcomeProtection("OP-gone", "SRC-D", 1, "D")

        host_a = _minimal_host(
            ("A", "B", "C", "D"),
            active_seats=("A", "B", "C"),
            continuous_effects=[op_late, op_early, op_departed],
        )
        host_b = _minimal_host(
            ("A", "B", "C", "D"),
            active_seats=("C", "A", "B"),
            continuous_effects=[op_early, op_departed, op_late],
        )
        with patch.object(
            damage_results_module,
            "evaluate_player_continuous_effects",
            wraps=evaluate_player_continuous_effects,
        ) as spy:
            effects_a = collect_damage_result_replacement_effects(host_a, sources=())
        effects_b = collect_damage_result_replacement_effects(host_b, sources=())

        self.assertEqual(["A", "B", "C"], [call.args[1] for call in spy.call_args_list])
        for call in spy.call_args_list:
            self.assertFalse(call.kwargs["include_keywords"])
            self.assertFalse(call.kwargs["include_protection"])

        self.assertEqual(effects_a, effects_b)
        self.assertEqual(2, len(effects_a))
        self.assertEqual(["SRC-C", "SRC-B"], [effect.source_id for effect in effects_a])
        self.assertEqual(
            [
                f"{CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER}:SRC-C:OP-early",
                f"{CONTROLLER_DAMAGE_LIFE_FLOOR_HANDLER}:SRC-B:OP-late",
            ],
            [effect.effect_id for effect in effects_a],
        )
        self.assertEqual({"eq": "C"}, effects_a[0].conditions["affected_player"])
        self.assertEqual({"eq": "B"}, effects_a[1].conditions["affected_player"])

    def test_damage_result_replacements_handle_missing_state_or_players(self):
        no_state_host = SimpleNamespace(
            active_seats=("A",),
            semantics=None,
            _semantic_event_sources=lambda *, zones=None: (),
            semantic_program_is_current_trusted=lambda _program: True,
        )
        no_players_host = SimpleNamespace(
            state=SimpleNamespace(continuous_effects=[]),
            active_seats=("A",),
            semantics=None,
            _semantic_event_sources=lambda *, zones=None: (),
            semantic_program_is_current_trusted=lambda _program: True,
        )
        self.assertEqual((), collect_damage_result_replacement_effects(no_state_host, sources=()))
        self.assertEqual((), collect_damage_result_replacement_effects(no_players_host, sources=()))


class Cr613_10DelegationReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = [row for row in base["cards"] if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}]
        fixture = folder / "cr613_10_b1w7.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "cr613_10_b1w7.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "CR 613.10 B1-w7 fixture",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_delegated_match_outcome_and_damage_results_replay_identically(self):
        game = self.session(613107)
        t0 = game.engine._next_zone_timestamp()
        t1 = game.engine._next_zone_timestamp()
        game.state.continuous_effects.extend([
            ResolvedTurnMatchOutcomeProtection("OP-2", "S-2", t1, "C"),
            ResolvedTurnMatchOutcomeProtection("OP-1", "S-1", t0, "A"),
        ])
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        before_outcome = current_match_outcome_restrictions(game.engine)
        before_damage = collect_damage_result_replacement_effects(game.engine, sources=())

        self.assertEqual(frozenset({"A", "C"}), before_outcome.loss_prohibited)
        self.assertEqual(frozenset({"A", "B", "C", "D"}), before_outcome.win_prohibited)
        self.assertEqual(["S-1", "S-2"], [e.source_id for e in before_damage])

        replayed = self.replay(game, load=True)
        self.assertEqual(before_hash, authoritative_state_hash(replayed.state))
        self.assertEqual(before_outcome, current_match_outcome_restrictions(replayed.engine))
        self.assertEqual(before_damage, collect_damage_result_replacement_effects(replayed.engine, sources=()))


if __name__ == "__main__":
    unittest.main()
