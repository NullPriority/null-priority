import unittest
from unittest.mock import patch

from tests import test_repair284_exit as fixtures
from quorune.combat_damage_sequence import CombatDamageAssignmentSequence
from quorune.compensated_turn_control import ACTIVE_GRANTS, PENDING_GRANTS, TurnControlGrant
from quorune.record import authoritative_state_hash
from quorune.session import submit_self_concession
from quorune.stack_resolution_inputs import StackResolutionInputs


class PendingExit(unittest.TestCase):
    setUpClass = classmethod(fixtures.ExitTests.setUpClass.__func__)
    setUp = fixtures.ExitTests.setUp

    def test_repair287_concede_PendingExit_damage(self):
        host = self.host
        host.permissions.issue(
            kind="combat.damage", role="pilot", actors=["D"], allowed_actions=["assign_damage"],
            payload_by_actor={"D": {}},
            continuation={"combat_damage_sequence": CombatDamageAssignmentSequence(("D",)).to_dict()},
        )
        payload = {"decision_id": host.state.pending_decision.decision_id, "confirm_concede": True}
        initial = StackResolutionInputs({}, {})
        before = authoritative_state_hash(host.state)
        with patch.object(host, "_start_damage_assignments", side_effect=ValueError("stale")):
            self.assertIsNone(submit_self_concession(host, "pilot:D", payload, initial)[2])
        self.assertEqual(before, authoritative_state_hash(host.state))
        with patch.object(host, "_start_damage_assignments") as restart, patch.object(host, "pump"):
            grant = submit_self_concession(host, "pilot:D", payload, initial)[2]
            self.assertIsNotNone(grant)
            restart.assert_called_once_with()
        self.assertNotIn("D", host.active_seats)
        self.assertIsNone(host.state.pending_decision)
        self.assertIsNone(submit_self_concession(host, "pilot:D", payload, initial)[2])

    def test_repair287_concede_PendingExit_control(self):
        host = self.host
        stats = host.state.players["A"].stats
        surviving = TurnControlGrant("B", None).to_dict()
        stats.update(turn_controlled_by="D", next_turn_controlled_by="C")
        for key in (ACTIVE_GRANTS, PENDING_GRANTS):
            stats[key] = [surviving, TurnControlGrant("D", None).to_dict()]
        host.state.turn_order = list("DCBA")
        host.state.priority_player = "D"
        host._eliminate_players(["C", "D"], reason="conceded")
        self.assertEqual(host.state.priority_player, "B")
        self.assertEqual(host._next_active_after("D"), "B")
        self.assertEqual(host._next_active_after("B"), "A")
        self.assertNotIn("turn_controlled_by", stats)
        self.assertNotIn("next_turn_controlled_by", stats)
        for key in (ACTIVE_GRANTS, PENDING_GRANTS):
            self.assertEqual(stats[key], [surviving])
