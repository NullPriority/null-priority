import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.rules.team_combat import TeamCombat
from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.team import TeamLedger


class CombatRoles(unittest.TestCase):
    def test_repair279_combat_CombatRoles_direction(self):
        seats = tuple("ABCD")
        config = NS()
        state = NS(active_player="A", players=dict.fromkeys(seats), config=config,
                   phase="combat", step="beginning_combat")
        host = NS(state=state, active_seats=seats)
        with patch.object(TeamLedger, "read", return_value=TeamLedger()):
            for mode, expected in ((Attack.MULTIPLE, tuple("BCD")),
                                   (Attack.RIGHT, ("D",)), (Attack.LEFT, ("B",))):
                config.multiplayer = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats, attack=mode)
                self.assertEqual(TeamCombat.read(host).defending, expected)
            state.step = "declare_attackers"
            state.combat = NS(damage_sequence_id="CD1", defending_players=["B"])
            self.assertEqual(TeamCombat.read(host).defending, ("B",))
            host.active_seats = tuple("ACD")
            state.combat.defending_players.clear()
            self.assertEqual(TeamCombat.read(host).defending, ())

    def test_delegate(self):
        sides = TeamCombat(("A", "C"), ("B", "D"), True)
        with patch("quorune.rules.opponent_block_control.chooser") as choose:
            choose.side_effect = ["B", "D", "A", "A", "A", "C"]
            self.assertIsNone(sides.blocking_delegate(None))
            self.assertEqual(sides.blocking_delegate(None), "A")
            with self.assertRaises(GameRuleError):
                sides.blocking_delegate(None)
        cards = {s: NS(controller=s, ref=s+"1") for s in "ABCD"}
        players = {s: NS(zones={"battlefield": [s]}) for s in cards}
        host = NS(state=NS(players=players, cards=cards))
        blocks = {"D1": "A1", "B1": "C1"}
        self.assertEqual(sides.split_blocks(host, {"blocks": blocks}),
                         {"B": {"blocks": {"B1": "C1"}}, "D": {"blocks": {"D1": "A1"}}})
        for invalid in ({"blocks": {"A1": "C1"}}, {"blocks": blocks, "mana": {}},
                        {"blocks": blocks, "payment": {"W": 1}}):
            with self.assertRaises(GameRuleError):
                sides.split_blocks(host, invalid)

    def test_repair279_combat_CombatRoles_stale(self):
        sides = TeamCombat(("A", "C"), ("B", "D"), True)
        frame = {"combat_sides": sides.snapshot(), "team_delegate": "A"}
        decision = NS(actors=["A"], responses={"A": {"blocks": {}}}, continuation=frame)
        host = NS(_combat_sides=lambda: sides, state=NS())
        with patch("quorune.rules.opponent_block_control.chooser", return_value="C"):
            with self.assertRaisesRegex(GameRuleError, "Defending side changed"):
                CommanderEngine._complete_blockers(host, decision)
