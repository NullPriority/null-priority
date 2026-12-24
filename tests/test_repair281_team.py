import unittest
from types import SimpleNamespace as NS

from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.permissions import CapabilityManager, PermissionDenied
from quorune.opening_hand_model import OpeningOrder, OpeningHandFrame


class TeamAuthority(unittest.TestCase):
    def setUp(self):
        config = GameConfig(format_name="two_headed_giant",
                            giant_teams=dict(zip("ABCD", "xxyy")),
                            giant_order=(("B", "A"), ("D", "C")))
        self.state = NS(config=config, turn_order=list("CADB"), priority_player="C",
                        players={s: NS(seat=s, stats={}, in_game=True, kept_hand=False)
                                 for s in "ABCD"}, revision=4, ref_counters={}, capabilities={},
                        pending_decision=None, mulligan_round=2, turn_sequence=5, game_over=False)
        self.manager = CapabilityManager(self.state)

    def submit(self, seat, action, **payload):
        token = next(key for key, cap in self.state.capabilities.items() if cap.actor == seat)
        return self.manager.authorize(token=token, principal="pilot:" + seat,
                                      action=action, payload=payload)

    def test_repair281_team_TeamAuthority_round(self):
        self.state.players["D"].kept_hand = True
        decision = self.manager.issue(kind="mulligan.declare", role="pilot", actors=["B"],
                                      allowed_actions=["keep", "mulligan"],
                                      continuation=dict(round=2, actors=list("DCBA"),
                                                        index=2, mulliganers=["C"]))
        for change in (dict(round=1), dict(index=True), dict(mulliganers=["D"]),
                       dict(actors=list("CDBA")), dict(actors=list("DCBB"))):
            original = decision.continuation
            decision.continuation = {**original, **change}
            with self.assertRaises(GameRuleError):
                self.submit("B", "keep")
            decision.continuation = original
        self.assertEqual(self.submit("B", "mulligan").capability.actor, "B")

    def test_private_bottom(self):
        self.state.players["D"].kept_hand = True
        self.manager.issue(kind="mulligan.bottom", role="pilot", actors=["C"],
                           allowed_actions=["bottom"], continuation=dict(
                               round=2, actors=list("CBA"), index=0, mulliganers=[]))
        self.state.players["C"].kept_hand = True
        with self.assertRaises(GameRuleError):
            self.submit("C", "bottom")
        self.state.players["C"].kept_hand = False
        self.assertEqual(self.submit("C", "bottom").capability.actor, "C")

    def test_repair281_team_TeamAuthority_order(self):
        order = OpeningOrder.read(self.state)
        frame = OpeningHandFrame(order.seats, (), version=2)
        self.assertEqual(order.select(frame, ("D", "C"), "first:C"), tuple("CDBA"))
        with self.assertRaises(GameRuleError):
            order.select(frame, ("D", "C"), "first:B")

    def test_repair281_team_TeamAuthority_priority(self):
        decision = self.manager.issue(
            kind="priority", role="pilot", actors=["C", "D"],
            allowed_actions=["pass", "roll_planar"], payload_by_actor={
                "C": {"legal": {"actions": []}},
                "D": {"legal": {"actions": [{"action": "roll_planar"}]}},
            })
        with self.assertRaises(PermissionDenied):
            self.submit("C", "roll_planar")
        self.manager.record_response(self.submit("C", "pass", pass_turn_sequence=5))
        with self.assertRaises(PermissionDenied):
            self.submit("D", "roll_planar", payer="C")
        self.state.turn_sequence = 6
        with self.assertRaises(GameRuleError):
            self.submit("D", "roll_planar")
        self.state.turn_sequence = 5
        self.assertEqual(self.submit("D", "roll_planar").capability.actor, "D")
        self.assertEqual(list(decision.responses), ["C"])
