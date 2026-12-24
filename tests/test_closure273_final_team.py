import unittest

from quorune.combat_relationship_state import (
    AttackDeclarationAssignment as Attack, BlockDeclarationAssignment as Block,
    CombatRelationshipStateError, commit_block_declaration,
)
from quorune.rules.team_combat import TeamCombat
from tests import test_closure273_join_battle as fixtures


class TeamCommit(unittest.TestCase):
    def setUp(self):
        self.game = fixtures.BattleConnections()
        self.game.setUp()

    def test_coalition(self):
        g = self.game
        for sides in (TeamCombat(("A",), ("B", "C", "D"), True),
                      TeamCombat(("D", "C", "A"), ("B",), True)):
            g.setUp()
            g.declare(Attack("x", "B", "player", "B"), controller=sides)
            commit_block_declaration(g.state.combat, g.cards, controller=sides,
                                     assignments=(Block("w", "x"),))
            self.assertEqual("x", g.w.blocking)
            self.assertEqual({"x": "B"}, g.state.combat.attackers)

    def test_invalid_groups(self):
        g = self.game
        for bad in (TeamCombat(("A",), ("A", "B"), True),
                    TeamCombat(("A",), (), True),
                    TeamCombat(("A",), (" ",), True),
                    TeamCombat(["A"], ("B",), True),
                    TeamCombat(("A", "C"), ("B", "D", "E"), True),
                    TeamCombat(("A",), ("B",), False)):
            with self.assertRaises(CombatRelationshipStateError):
                g.declare(Attack("x", "B", "player", "B"), controller=bad)
            self.assertFalse(g.state.combat.attackers)

    def test_walker_becomes_battle(self):
        g = self.game
        g.w.types.add("planeswalker")
        g.declare(Attack("x", "w", "planeswalker", "B", "w@1"))
        commit_block_declaration(g.state.combat, g.cards, controller="B",
                                 assignments=(Block("w", "x"),))
        g.w.types = {"planeswalker", "battle"}
        self.assertTrue(g.stabilize())
        self.assertIsNone(g.w.blocking)
        g.w.types = {"battle"}
        self.assertTrue(g.stabilize())
        g.w.battle_protector = "D"
        self.assertFalse(g.stabilize())
        g.w.battle_protector = "B"
        self.assertFalse(g.stabilize())
