import unittest
from types import SimpleNamespace as NS

from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.opening_hand_model import OpeningOrder
from quorune.permissions import CapabilityManager
from quorune.rules.mulligan_redraw import issue_bottom_choices
from quorune.turn_priority_owner import TurnPriorityDecisionOwner


class TeamRound(unittest.TestCase):
    def setUp(self):
        config = GameConfig(format_name="two_headed_giant", free_mulligans=0,
                            giant_teams=dict(zip("ABCD", "xxyy")),
                            giant_order=(("B", "A"), ("D", "C")))
        players = {s: NS(seat=s, kept_hand=False, in_game=True, stats={},
                         mulligan_status="pending", mulligan_penalty=0,
                         mulligans_taken=0, zones={"hand": []}) for s in "ABCD"}
        self.state = s = NS(config=config, players=players, turn_order=list("CDAB"),
                            phase="setup", step="mulligan", mulligan_round=0,
                            pending_decision=None, revision=1, ref_counters={}, capabilities={},
                            started=False, game_over=False, cards={}, stack=[], turn_sequence=1,
                            priority_player="D", active_player="D")
        self.host = NS(state=s, permissions=CapabilityManager(s), _log=lambda *a, **kw: None,
                       _opening_hand_size=lambda seat: 7, _mulligan_hand_payload=lambda seat: {},
                       active_seats=list("CDAB"), _priority_action_hints=lambda seat: {"actions": []})
        self.host._mulligan_limit_reached = lambda seat: CommanderEngine._mulligan_limit_reached(self.host, seat)

    def test_team_start(self):
        CommanderEngine._issue_mulligan_declaration(self.host)
        decision = self.state.pending_decision
        self.assertEqual(decision.actors, ["D"])
        self.assertEqual(decision.continuation["actors"], list("DCBA"))
        self.state.turn_order = list("ABCD")
        with self.assertRaises(GameRuleError):
            OpeningOrder.read(self.state).validate_declaration(self.state, decision, "D")
        self.state.config.giant_order = (("D", "B"), ("A", "C"))
        with self.assertRaises(GameRuleError):
            OpeningOrder.read(self.state)

    def test_repair283_team_TeamRound_zero(self):
        self.state.players["D"].kept_hand = True
        player = self.state.players["C"]
        player.mulligans_taken = player.mulligan_penalty = 7
        CommanderEngine._issue_mulligan_declaration(self.host)
        decision = self.state.pending_decision
        self.assertEqual(decision.actors, ["C"])
        self.assertEqual(decision.allowed_actions, ["keep"])

    def test_paid(self):
        for seat in "DA":
            player = self.state.players[seat]
            player.mulligans_taken = player.mulligan_penalty = 1
            player.mulligan_status = "bottoming"
            player.zones["hand"] = [seat]
            self.state.cards[seat] = NS(ref=seat, printed_name=seat)
        for group in ("D", "AD", "DD"):
            with self.assertRaises(GameRuleError):
                issue_bottom_choices(self.host, group)
            self.assertIsNone(self.state.pending_decision)
        issue_bottom_choices(self.host, "DA")
        decision = self.state.pending_decision
        self.assertTrue(decision.simultaneous)
        self.assertEqual(decision.payload_by_actor["D"]["hand"], [{"id": "D", "name": "D"}])

    def test_repair283_team_TeamRound_window(self):
        owner = TurnPriorityDecisionOwner(self.host)
        decision = owner.issue_priority("D")
        self.assertEqual(owner.current_priority_members(self.state, decision), ("D", "C"))
        self.state.active_player = "A"
        with self.assertRaises(GameRuleError):
            owner.current_priority_members(self.state, decision)
