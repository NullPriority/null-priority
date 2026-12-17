import unittest
from unittest.mock import Mock, patch

from quorune.effect_runtime.damage_life_and_turns import _apply_control_next_turn
from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.permissions import CapabilityManager, PermissionDenied, current_turn_controller
from quorune.turn_step_owner import TurnStepOwner


class SharedControl(unittest.TestCase):
    def setUp(self):
        config = GameConfig(format_name="two_headed_giant",
                            giant_teams=dict(zip("ABCD", "xxyy")))
        players = {seat: PlayerState(seat, seat) for seat in "ABCD"}
        self.state = GameState("shared", config, players, {}, {}, {}, list("BADC"), None, None)
        self.state.started = True
        self.host = Mock(state=self.state, active_seats=list("BADC"))
        self.manager = CapabilityManager(self.state)

    def schedule(self, actor, target):
        result = _apply_control_next_turn(
            self.host, {"player": target, "turn_control_lifetime_version": 1},
            actor=actor, operation="control_next_turn", reason="test")
        self.assertEqual(result, target)

    def begin(self, seat):
        owner = TurnStepOwner(self.host)
        with patch.object(owner, "enter_step"), patch.object(
                owner, "_first_unskipped_turn", side_effect=lambda entry, **kw: entry):
            owner.begin_turn(TurnEntry("T" + seat, seat))

    def test_promotion(self):
        self.schedule("D", "B")
        self.schedule("C", "A")
        self.assertNotIn("next_turn_controlled_by", self.state.players["A"].stats)
        self.assertIsNone(current_turn_controller(self.state, "A"))
        self.begin("B")
        self.assertEqual([current_turn_controller(self.state, s) for s in "ABCD"],
                         ["C", "C", None, None])
        self.begin("D")
        self.assertIsNone(current_turn_controller(self.state, "A"))
        self.assertIsNone(current_turn_controller(self.state, "B"))

    def test_partner_control(self):
        self.schedule("B", "A")
        self.begin("B")
        self.assertIsNone(current_turn_controller(self.state, "B"))
        self.assertEqual(current_turn_controller(self.state, "A"), "B")

    def test_revocation(self):
        self.schedule("C", "A")
        self.begin("B")
        self.manager.issue(kind="priority", role="pilot", actors=["B", "A"],
                           allowed_actions=["pass", "concede"])
        grants = list(self.state.capabilities.values())
        grant = next(g for g in grants if g.actor == "A" and g.principal == "pilot:C")
        self.assertEqual(grant.allowed_actions, ["pass"])
        self.assertTrue(any(g.principal == "pilot:A" and g.allowed_actions == ["concede"]
                            for g in grants))
        self.state.players["C"].in_game = False
        with self.assertRaises(PermissionDenied):
            self.manager.authorize(token=grant.token, principal="pilot:C", action="pass", payload={})
        self.assertFalse(grant.consumed)

    def test_pending_concession(self):
        for kind in ("combat.damage", "trigger.nominate", "trigger.order",
                     "permanent.timestamp_order", "permanent.transform_opponent"):
            self.state.pending_decision = None
            pending = self.manager.issue(kind=kind, role="pilot", actors=["A"],
                                         allowed_actions=["choose"])
            issue = self.manager.concession_capability
            self.assertIsNone(issue("pilot:C", "stale"))
            self.assertIsNone(issue("spectator", pending.decision_id))
            grant = issue("pilot:C", pending.decision_id)
            self.assertEqual((grant.actor, grant.allowed_actions), ("C", ["concede_self"]))
            pending.responses["A"] = {"action": "choose"}
            self.assertIsNone(issue("pilot:C", pending.decision_id))
