import unittest
from types import SimpleNamespace as NS

from quorune.commander import StartingLife
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.opening_hand import _opening_selection
from quorune.opening_hand_model import OpeningOrder, OpeningHandFrame
from quorune.team import GiantLimits


class TeamOpening(unittest.TestCase):
    def setUp(self):
        self.config = GameConfig(format_name="two_headed_giant",
                                 giant_teams=dict(zip("ABCD", "xxyy")),
                                 giant_order=(("B", "A"), ("D", "C")))
        self.state = NS(config=self.config, players=dict.fromkeys("ABCD"),
                        turn_order=list("CADB"))

    def test_repair280_team_TeamOpening_rotation(self):
        order = OpeningOrder.read(self.state)
        self.assertEqual(order.blocks, (("D", "C"), ("B", "A")))
        frame = OpeningHandFrame(order.seats, (), version=2)
        self.assertEqual(order.order_pilot(frame, order.blocks[0]), "D")
        self.assertEqual(order.select(frame, order.blocks[0], "first:C"), tuple("CDBA"))
        self.assertEqual(self.state.turn_order, list("CADB"))
        self.config.giant_order = (("B", "A"), ("C", "D"))
        with self.assertRaises(GameRuleError):
            OpeningOrder.read(self.state).order_pilot(frame, order.blocks[0])
        self.state.turn_order.pop()
        with self.assertRaises(GameRuleError):
            OpeningOrder.read(self.state)

    def test_response(self):
        response = {"choices": {"opening_action": "first:C"}}
        decision = NS(responses={"D": response})
        self.assertEqual(_opening_selection(decision, "D"), "first:C")
        response["opening_action"] = "first:D"
        with self.assertRaises(GameRuleError):
            _opening_selection(decision, "D")
        decision.responses = {"D": {}, "C": {}}
        with self.assertRaises(GameRuleError):
            _opening_selection(decision, "D")

    def test_repair280_team_TeamOpening_limits(self):
        life = StartingLife.resolve(self.config, "ABCD")
        self.assertEqual([life.for_player(s) for s in "ABCD"], [30] * 4)
        self.assertEqual(GiantLimits.for_sides((tuple("ABC"), tuple("DEF"))),
                         GiantLimits(45, 20))
        with self.assertRaises(ValueError):
            GiantLimits.for_sides((tuple("AB"), tuple("DEF")))
