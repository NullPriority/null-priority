import unittest
from unittest.mock import Mock, patch

from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, BlockDeclarationAssignment, CombatRelationshipStateError,
    commit_attack_declaration, commit_block_declaration, previous_defender,
)
from quorune.life_state import LifeStateError, pay_life_costs
from quorune.permissions import CapabilityManager
from tests import test_repair284_teams as fixture
from tests.test_impl247_28 import table


class TeamCommit(unittest.TestCase):
    def test_repair285_teams_TeamCommit_identity(self):
        host = fixture.TeamEdges()
        host.setUp()
        combat = host.state.combat
        card = host.cards["A"]
        attack = AttackDeclarationAssignment("A", "D", "player", "D")
        card.object_id = "C"
        with self.assertRaises(CombatRelationshipStateError):
            commit_attack_declaration(combat, host.cards, controller=host.sides, assignments=[attack])
        card.object_id = "A"
        commit_attack_declaration(combat, host.cards, controller=host.sides, assignments=[attack])
        rows = [BlockDeclarationAssignment("B", "A")]
        card.logical_object_id = "A@2"
        self.assertIsNone(previous_defender(host, "A", "D"))
        with self.assertRaises(CombatRelationshipStateError):
            commit_block_declaration(combat, host.cards, controller=host.sides, assignments=rows)
        self.assertFalse(combat.blockers)
        card.logical_object_id = "A@1"
        self.assertEqual(previous_defender(host, "A", "D"), "D")
        commit_block_declaration(combat, host.cards, controller=host.sides, assignments=rows)
        self.assertEqual(combat.blockers["A"], ["B"])

    def test_repair285_teams_TeamCommit_prices(self):
        host = table()
        host._log = Mock()
        host.state.players["A"].life = host.state.players["B"].life = 5
        with patch("quorune.semantic_runtime.life_replacements.loss_multiplier_payment") as discover:
            with self.assertRaisesRegex(LifeStateError, "Combined"):
                pay_life_costs(host, [("A", 2), ("B", 4)])
            discover.assert_not_called()
        paid = pay_life_costs(host, [("A", 2), ("B", 3)])
        self.assertEqual(paid[-1].after, 0)

    def test_repair285_teams_TeamCommit_catalog(self):
        from tests.test_repair283_team import TeamRound
        window = TeamRound()
        window.setUp()
        window.state.phase_index, window.state.priority_passes = 2, []
        offers = {"C": {"legal": {"actions": []}}, "D": {"legal": {"actions": []}}}
        decision = CapabilityManager(window.state).issue(
            kind="priority", role="pilot", actors=["D", "C"],
            allowed_actions=["pass", "concede"], payload_by_actor=offers)
        offers["C"]["legal"]["actions"].append({"action": "cast"})
        self.assertEqual(decision.payload_by_actor["C"]["legal"]["actions"], [])
        self.assertIn("concede", CapabilityManager.team_actions(decision, "D"))
