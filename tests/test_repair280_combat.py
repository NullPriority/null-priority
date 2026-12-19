import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.attack_transition_engine_adapter import EngineAttackTransitionQuery, AttackTransitionError
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment as Attack, CombatRelationshipStateError,
    commit_attack_declaration, previous_defender,
)
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.rules.team_combat import TeamCombat


class Routing(unittest.TestCase):
    def setUp(self):
        self.sides = TeamCombat(("A", "C"), ("B", "D"), True)
        cards = {s: NS(object_id=s, controller=s, ref=s+"1", zone="battlefield", phased_out=False,
                       logical_object_id=s+"@1", attacking=None) for s in "ABCD"}
        players = {s: NS(zones={"battlefield": [s]}) for s in cards}
        self.state = NS(players=players, cards=cards, combat=CombatState())
        self.host = NS(state=self.state, semantics=NS(programs_for_event=lambda _: ()))

    def test_groups(self):
        with patch("quorune.rules.opponent_block_control.chooser") as choose:
            choose.side_effect = ["A", "D"] * 3 + ["A", "A"]
            offers, frame = self.sides.block_offers(
                self.host, [], [], ["D1", "B1"], {"D1": ["A1"], "B1": ["C1"]},
                {}, NS(projection=lambda: {}), ())
            self.assertEqual(list(offers), ["A", "D"])
            self.assertEqual(offers["A"]["blockers"], ["B1"])
            self.assertNotIn("payment", offers["A"])
            self.assertIn("payment", offers["D"])
            decision = NS(actors=list(offers), continuation=frame,
                          responses={"D": {"blocks": {}}, "A": {"blocks": {"B1": "C1"}}})
            result, delegated = self.sides.block_responses(self.host, decision)
            self.assertEqual(delegated, {"B"})
            self.assertEqual(result["B"], decision.responses["A"])
            decision.responses["A"]["blocks"] = {"D1": "A1"}
            with self.assertRaisesRegex(GameRuleError, "team blocker"):
                self.sides.block_responses(self.host, decision)
            with self.assertRaisesRegex(GameRuleError, "side changed"):
                self.sides.block_responses(self.host, decision)

    def test_attack(self):
        combat = self.state.combat
        valid = Attack("A", "D", "player", "D")
        with self.assertRaises(CombatRelationshipStateError):
            commit_attack_declaration(combat, self.state.cards, controller=self.sides,
                                      assignments=(valid, Attack("C", "A", "player", "A")))
        self.assertFalse(combat.attackers)
        commit_attack_declaration(combat, self.state.cards, controller=self.sides, assignments=(valid,))
        query = EngineAttackTransitionQuery(self.host)
        self.assertEqual(query.recipient("A").defending_player, "D")
        combat.attack_target_context["A"].update(target="B", defending_player="B")
        with self.assertRaises(AttackTransitionError):
            query.recipient("A")
        self.assertEqual(previous_defender(self.host, "A", "D"), "D")
        del combat.last_attacks["A"]["attacker"]
        self.assertIsNone(previous_defender(self.host, "A", "D"))

    def test_players(self):
        from quorune.block_transition_engine_adapter import _block_player_contexts, BlockTransitionError
        combat = self.state.combat
        self.host.active_seats = tuple("ABCD")
        for seat, card in self.state.cards.items():
            card.object_id = seat
            card.blocking = "A"
        for seat in "CA":
            self.state.cards[seat].attacking = combat.attackers[seat] = "B"
        combat.blockers.update(C=["B"], A=["B", "D"])
        event = NS(shared_combat=self.sides,
                   assignments=[NS(blocker_object_id=s) for s in "BBD"])
        contexts = _block_player_contexts(self.host, event, False)
        self.assertEqual(contexts["B"], {"attacking_player_candidates": ("A", "C")})
        self.assertEqual(contexts["D"], {"attacking_player": "A"})
        self.state.cards["D"].phased_out = True
        with self.assertRaises(BlockTransitionError):
            _block_player_contexts(self.host, event, False)
