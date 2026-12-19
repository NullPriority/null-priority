"""Outcomes are reduced over public seat identities before departures."""
import unittest
from dataclasses import replace
from itertools import permutations

from quorune.state_based_execution import OutcomeRoster, StateBasedExecutionError


SEATS = tuple("ABCDEF")
TEAMS = (("A", "B"), ("C", "D"), ("E", "F"))
BASE = OutcomeRoster(SEATS, SEATS, TEAMS)


def scopes(**rows):
    return tuple((s, frozenset(rows.get(s, ""))) for s in SEATS)


class OutcomeTests(unittest.TestCase):
    def test_victory_includes_departed_partner(self):
        roster = replace(BASE, active=tuple("BCEF"))
        partial = roster.resolve(losses=("E", "C"))
        self.assertEqual((), partial.winners)
        self.assertEqual((TEAMS[1],), partial.lost_teams)
        for order in permutations("CEF"):
            batch = roster.resolve(losses=order)
            self.assertEqual(tuple("CEF"), batch.losses)
            self.assertEqual(TEAMS[0], batch.winners)
            self.assertEqual(TEAMS[1:], batch.lost_teams)
            self.assertFalse(batch.game_draw)

    def test_loss_overrides_simultaneous_win(self):
        self.assertEqual(("B",), BASE.resolve(wins=("B",)).winners)
        for wins in permutations("BD"):
            batch = BASE.resolve(wins=wins, losses=("B",))
            self.assertEqual(("B",), batch.losses)
            self.assertEqual(("D",), batch.winners)
            self.assertEqual((), batch.lost_teams)
        self.assertFalse(BASE.resolve(wins=("B",), losses=("B",)).winners)

    def test_emperor_and_general(self):
        roster = replace(BASE, emperors=frozenset("ACE"))
        self.assertEqual(TEAMS[0], roster.resolve(wins=("A",)).winners)
        self.assertEqual(("B",), roster.resolve(wins=("B",)).winners)
        self.assertEqual(("B",), roster.resolve(losses=("B",)).losses)
        defeat = roster.resolve(wins=("B",), losses=("A",))
        self.assertEqual(TEAMS[0], defeat.losses)
        self.assertFalse(defeat.winners)
        self.assertFalse(defeat.game_draw)

    def test_all_remaining_sides_lose(self):
        roster = replace(BASE, active=tuple("AC"))
        batch = roster.resolve(losses=("C", "A"))
        self.assertEqual(TEAMS[:2], batch.lost_teams)
        self.assertEqual((), batch.winners)
        self.assertTrue(batch.game_draw)
        self.assertFalse(roster.resolve(losses=("C",)).game_draw)
        self.assertEqual(TEAMS[0], roster.resolve(losses=("C",)).winners)

    def test_win_effect_uses_opponents_in_frozen_range(self):
        roster = replace(BASE, ranges=scopes(A="BC", C="AE"))
        first = roster.resolve(wins=("A",))
        self.assertEqual(("C",), first.losses)
        self.assertFalse(first.winners)
        self.assertFalse(first.lost_teams)
        self.assertFalse(roster.resolve(wins=("A",), protected=("C",)).losses)
        for order in permutations("CA"):
            simultaneous = roster.resolve(wins=order)
            self.assertEqual(tuple("ACE"), simultaneous.losses)
            self.assertFalse(simultaneous.winners)
            self.assertFalse(simultaneous.game_draw)

    def test_draw_uses_controller_not_target(self):
        roster = replace(BASE, ranges=scopes(B="C", C="AF"))
        batch = roster.resolve(draw_controllers=("B",))
        self.assertEqual(tuple("BC"), batch.draws)
        self.assertEqual((), batch.drawn_teams)
        self.assertEqual((), batch.losses)
        self.assertFalse(batch.game_draw)
        self.assertFalse(batch.winners)
        self.assertTrue(BASE.resolve(draw_controllers=("B",)).game_draw)
        for order in permutations("CB"):
            both = roster.resolve(draw_controllers=order)
            self.assertEqual(tuple("ABCF"), both.draws)
            self.assertEqual((TEAMS[0],), both.drawn_teams)
            self.assertFalse(both.game_draw)

    def test_draw_aggregates_only_remaining_members(self):
        roster = replace(BASE, active=SEATS[1:], ranges=scopes(B="C")[1:])
        batch = roster.resolve(draw_controllers=("B",))
        self.assertEqual((TEAMS[0],), batch.drawn_teams)
        self.assertEqual((), batch.lost_teams)
        self.assertEqual(tuple("BC"), batch.draws)
        self.assertFalse(batch.game_draw)

    def test_drawing_emperor_propagates_once(self):
        roster = replace(BASE, ranges=scopes(D="A", B="F"), emperors=frozenset("ACE"))
        batch = roster.resolve(draw_controllers=("D",))
        self.assertEqual(tuple("ABD"), batch.draws)
        self.assertEqual((TEAMS[0],), batch.drawn_teams)
        self.assertFalse(batch.losses)
        self.assertFalse(batch.game_draw)
        self.assertEqual(tuple("BF"), roster.resolve(draw_controllers=("B",)).draws)

    def test_pair_protection_precedes_departure(self):
        roster = OutcomeRoster(SEATS[:4], SEATS[:4], TEAMS[:2], giant=True)
        protected = roster.resolve(losses=("A",), protected=("B",))
        self.assertFalse(protected.losses)
        self.assertFalse(protected.winners)
        result = roster.resolve(losses=("A",))
        self.assertEqual(TEAMS[0], result.losses)
        self.assertEqual(TEAMS[1], result.winners)
        self.assertTrue(roster.resolve(losses=("A", "D")).game_draw)

    def test_reject_stale_or_ambiguous_inputs(self):
        for roster in (
            replace(BASE, ranges=scopes()[:-1]),
            replace(BASE, ranges=scopes(A="X")),
            replace(BASE, ranges=scopes() + scopes()[:1]),
            replace(BASE, emperors=frozenset("ABC")),
            replace(BASE, teams=TEAMS + (("A",),)),
            replace(BASE, active=tuple("BB")),
            replace(BASE, active=SEATS[1:]),
        ):
            with self.subTest(roster=roster), self.assertRaises(StateBasedExecutionError):
                roster.resolve(wins=("A",))
        with self.assertRaises(StateBasedExecutionError):
            BASE.resolve(wins=("A", "C"))
        with self.assertRaises(StateBasedExecutionError):
            BASE.resolve(draw_controllers=("A",), losses=("C",))

    def test_frozen_snapshot_and_team_iteration_order(self):
        rows = [(s, set("BC") if s == "A" else set()) for s in SEATS]
        roster = replace(BASE, ranges=tuple(rows))
        rows[0][1].clear()
        self.assertEqual(("C",), roster.resolve(wins=("A",)).losses)
        expected = BASE.resolve(losses=tuple("ABCD"))
        for order in permutations(TEAMS):
            swapped = replace(BASE, teams=tuple(tuple(reversed(g)) for g in order))
            self.assertEqual(expected, swapped.resolve(losses=tuple("DCBA")))
