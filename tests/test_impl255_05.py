"""Integration with the shared OutcomeRoster reducer and mirrored giant ledger."""
import unittest
from types import SimpleNamespace as NS

from quorune.rules.match_outcome_restrictions import (
    MatchOutcomeRestrictionKind, current_match_outcome_restrictions,
    static_match_outcome_restrictions,
)
from quorune.semantic_choices.intent_host import SemanticChoiceIntentHostMixin
from quorune.semantic_runtime.intents import EliminatePlayersIntent, WinGameIntent
from quorune.state_based_actions import player_loss_seats
from quorune.state_based_execution import OutcomeRoster
from quorune.team import TeamLedger
from quorune.turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection


class Table(SemanticChoiceIntentHostMixin):
    def __init__(self):
        seats = tuple("DCBA")
        config = NS(format_name="two_headed_giant", commander_damage_to_lose=21,
                    giant_teams=dict(zip(seats, "xyxy")))
        self.state = NS(
            config=config, turn_order=seats, continuous_effects=[], game_over=False,
            players={s: NS(life=30, poison=0, attempted_empty_draw=False,
                           commander_damage_received={}, library=[]) for s in seats},
            active_seats=lambda: self.active_seats,
        )
        self.active_seats = seats
        self.events = []
        self.permissions = NS(invalidate_current=lambda: None)

    def _semantic_event_sources(self, *, zones):
        return ()

    def _eliminate_players(self, seats, *, reason):
        self.events.append((reason, tuple(seats)))
        self.active_seats = tuple(s for s in self.active_seats if s not in seats)

    def _log(self, actor, event, message, *data, **kwargs):
        self.events.append((actor, event, message, data, kwargs))


class TeamResultTests(unittest.TestCase):
    def test_sba_shared_pool_boundaries_and_empty_draw(self):
        table = Table()
        state = table.state

        def losses():
            return player_loss_seats(state, table.active_seats)

        for seat in "AC":
            state.players[seat].life = 1
            state.players[seat].poison = 14
        self.assertEqual(losses(), ())
        state.players["A"].attempted_empty_draw = True
        self.assertEqual(losses(), ("C", "A"))
        state.players["A"].attempted_empty_draw = False
        for life, poison in ((0, 14), (-1, 0), (1, 15)):
            for seat in "AC":
                state.players[seat].life = life
                state.players[seat].poison = poison
            self.assertEqual(losses(), ("C", "A"))
        state.players["C"].poison = 14
        with self.assertRaises(ValueError):
            losses()

    def test_emperor_scope_freezes_before_simultaneous_departures(self):
        seats = tuple("ABCDEFGHI")
        groups = tuple(tuple(row) for row in ("ABC", "DEF", "GHI"))
        roles = frozenset("BEH")
        roster = OutcomeRoster(seats, seats, groups, roles)
        self.assertEqual(roster.resolve(wins=("B",)).winners, groups[0])
        self.assertEqual(roster.resolve(wins=("A",)).winners, ("A",))
        first = roster.resolve(losses=("D", "B"))
        self.assertEqual(first.losses, tuple("ABCD"))
        self.assertEqual(first.lost_teams, (groups[0],))
        self.assertEqual(first, roster.resolve(losses=("B", "D")))
        scopes = tuple((s, frozenset(seats[(i + offset) % len(seats)]
                                    for offset in (-1, 1))) for i, s in enumerate(seats))
        limited = OutcomeRoster(seats, seats, groups, roles, scopes)
        draw = limited.resolve(draw_controllers=("C",))
        self.assertEqual(draw.draws, tuple("ABCD"))
        self.assertEqual(draw.drawn_teams, (groups[0],))
        self.assertEqual(draw.losses, ())
        self.assertFalse(draw.game_draw)

    def test_pair_prohibition_never_targets_own_partner_as_opponent(self):
        table = Table()
        ledger = TeamLedger.read(table.state)
        active = frozenset(table.active_seats)
        for kind in MatchOutcomeRestrictionKind:
            restriction = static_match_outcome_restrictions(kind, "A", active, ledger=ledger)
            own, other = frozenset("AC"), frozenset("BD")
            if kind is MatchOutcomeRestrictionKind.CONTROLLER_CANNOT_WIN:
                own, other = other, own
            self.assertEqual(restriction.loss_prohibited, own)
            self.assertEqual(restriction.win_prohibited, other)
        solo = static_match_outcome_restrictions(
            MatchOutcomeRestrictionKind.CONTROLLER_CANNOT_LOSE, "A", active,
        )
        self.assertEqual(solo.loss_prohibited, frozenset("A"))
        self.assertEqual(solo.win_prohibited, frozenset("BCD"))

    def test_turn_effect_protects_partner_and_allows_partner_to_win(self):
        table = Table()
        table.state.continuous_effects.append(
            ResolvedTurnMatchOutcomeProtection("OP", "private-source", 0, "A")
        )
        rules = current_match_outcome_restrictions(table)
        self.assertEqual(rules.loss_prohibited, frozenset("AC"))
        self.assertEqual(rules.win_prohibited, frozenset("BD"))
        table.player_outcome_intent(EliminatePlayersIntent("B", ("C",), "effect"))
        table.player_outcome_intent(WinGameIntent("D", "D"))
        self.assertFalse(table.events)
        table.player_outcome_intent(WinGameIntent("C", "C"))
        self.assertTrue(table.state.game_over)
        self.assertEqual(table.events[0][3], ({"winners": ["C", "A"]},))
        self.assertNotIn("private-source", repr(table.events))

    def test_direct_loss_is_one_ordered_batch_and_rejects_stale_roster(self):
        traces = []
        for targets in (("C",), ("A",), ("A", "C")):
            table = Table()
            table.player_outcome_intent(EliminatePlayersIntent("D", targets, "effect"))
            self.assertEqual(table.events[0], ("effect", ("C", "A")))
            self.assertEqual(table.events[1][3], ({"winners": ["D", "B"]},))
            self.assertTrue(table.state.game_over)
            self.assertEqual(table.active_seats, ("D", "B"))
            traces.append(table.events)
        self.assertEqual(traces[1:], traces[:1] * 2)
        table = Table()
        table.state.config.giant_teams["A"] = "x"
        with self.assertRaises(ValueError):
            table.player_outcome_intent(EliminatePlayersIntent("D", ("A",), "effect"))
        self.assertFalse(table.events)
        self.assertFalse(table.state.game_over)
        self.assertEqual(table.active_seats, tuple("DCBA"))

    def test_unpaired_effect_and_departed_controller_preserve_solo_semantics(self):
        table = Table()
        table.state.config = NS(format_name="commander")
        table.state.continuous_effects.append(
            ResolvedTurnMatchOutcomeProtection("OP", "source", 1, "A")
        )
        table.active_seats = tuple("DCB")
        rules = current_match_outcome_restrictions(table)
        self.assertEqual(rules.loss_prohibited, frozenset())
        self.assertEqual(rules.win_prohibited, frozenset("BCD"))
        table.player_outcome_intent(WinGameIntent("B", "B"))
        table.player_outcome_intent(EliminatePlayersIntent("D", ("A",), "effect"))
        self.assertFalse(table.events)
        table.player_outcome_intent(EliminatePlayersIntent("D", ("C",), "effect"))
        self.assertEqual(table.events, [("effect", ("C",))])
        self.assertFalse(table.state.game_over)
