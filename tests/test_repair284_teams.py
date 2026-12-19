import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.block_transition_engine_adapter import _block_player_contexts, BlockTransitionError
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment as Attack, BlockDeclarationAssignment as Block,
    commit_attack_declaration, commit_block_declaration, CombatRelationshipStateError,
)
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.rules.team_combat import TeamCombat


class TeamEdges(unittest.TestCase):
    def setUp(self):
        self.sides = TeamCombat(("A", "C"), ("B", "D"), True)
        self.active_seats = tuple("ABCD")
        self.cards = {s: NS(controller=s, ref=s+"1", object_id=s, zone="battlefield",
                            logical_object_id=s+"@1", phased_out=False, attacking=None,
                            blocking=None) for s in self.active_seats}
        self.state = NS(combat=CombatState(), cards=self.cards,
                        players={s: NS(zones={"battlefield": [s]}) for s in self.cards})

    def _combat_sides(self):
        return self.sides

    @patch("quorune.rules.opponent_block_control.chooser", return_value="A")
    def test_joint_replacement(self, choose):
        offers, frame = self.sides.block_offers(
            self, ["A1"], [], ["D1", "B1"], {"B1": ["A1"], "D1": ["A1"]},
            {}, NS(projection=lambda: {}), ())
        self.assertEqual(list(offers), ["A"])
        self.assertNotIn("team_block_identities", offers["A"])
        response = {"blocks": {"D1": "A1"}}
        decision = NS(actors=list(offers), continuation=frame, responses={"A": response})
        self.assertEqual(self.sides.block_responses(self, decision)[0]["D"], response)
        self.cards["D"].logical_object_id = "D@2"
        with self.assertRaisesRegex(GameRuleError, "identity changed"):
            CommanderEngine._complete_blockers(self, decision)
        self.cards["D"].logical_object_id = "D@1"
        self.cards["D"].controller = "B"
        self.state.players["D"].zones["battlefield"].clear()
        self.state.players["B"].zones["battlefield"].append("D")
        with self.assertRaisesRegex(GameRuleError, "identity changed"):
            CommanderEngine._complete_blockers(self, decision)
        self.assertFalse(self.state.combat.blockers)

    def test_attacker_change(self):
        combat = self.state.combat
        commit_attack_declaration(combat, self.cards, controller=self.sides, assignments=(
            Attack("C", "B", "player", "B"), Attack("A", "D", "player", "D")))
        rows = (Block("B", "C"), Block("B", "A"))
        self.cards["B"].object_id = "D"
        with self.assertRaises(CombatRelationshipStateError):
            commit_block_declaration(combat, self.cards, controller=self.sides, assignments=rows)
        self.assertFalse(combat.blockers)
        self.cards["B"].object_id = "B"
        commit_block_declaration(combat, self.cards, controller=self.sides, assignments=rows)
        event = NS(shared_combat=self.sides, assignments=rows)
        self.assertEqual(_block_player_contexts(self, event, False)["B"],
                         {"attacking_player_candidates": ("A", "C")})
        self.cards["C"].logical_object_id = "C@2"
        with self.assertRaises(BlockTransitionError):
            _block_player_contexts(self, event, False)

    def test_history_identity(self):
        for kind in ("planeswalker", "battle"):
            self.state.combat = CombatState()
            self.cards["A"].attacking = None
            commit_attack_declaration(self.state.combat, self.cards, controller=self.sides,
                                      assignments=(Attack("A", "W", kind, "D", "W@1"),))
            combat = self.state.combat
            combat.attackers.clear()
            combat.attack_target_context.clear()
            self.cards["A"].attacking = None
            self.state.combat = CombatState.from_dict(combat.to_dict())
            lookup = CommanderEngine._defending_player_for_attacker
            self.assertEqual(lookup(self, "A", "W"), "D")
            del self.state.combat.last_attacks["A"]["logical_object_id"]
            self.assertIsNone(lookup(self, "A", "W"))
