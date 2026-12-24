import unittest
from unittest.mock import patch

from tests import test_repair284_exit as fixtures
from quorune.record import authoritative_state_hash
from quorune.session import submit_self_concession
from quorune.stack_resolution_inputs import StackResolutionInputs


class Departures(unittest.TestCase):
    setUpClass = classmethod(fixtures.ExitTests.setUpClass.__func__)
    setUp = fixtures.ExitTests.setUp

    def offer(self, kind="priority_action_cost"):
        host = self.host
        host.state.turn_order = list("DCBA")
        host.state.priority_player = "D"
        host.permissions.issue(
            kind="replacement.order", role="pilot", actors=["B"], allowed_actions=["choose"],
            payload_by_actor={"B": {}},
            continuation=dict(priority_seat="D", priority_action="activate",
                              replacement_resume_kind=kind),
        )
        return dict(decision_id=host.state.pending_decision.decision_id, confirm_concede=True)

    def submit(self, payload, actor="D"):
        return submit_self_concession(
            self.host, "pilot:" + actor, payload, StackResolutionInputs({}, {})
        )[2]

    def test_repair289_action_Departures_payment(self):
        host = self.host
        payload = self.offer()
        before = authoritative_state_hash(host.state)
        self.assertIsNone(self.submit(payload, "B"))
        with patch.object(host, "pump", side_effect=ValueError("rollback")):
            self.assertIsNone(self.submit(payload))
        self.assertEqual(before, authoritative_state_hash(host.state))
        self.assertIsNotNone(self.submit(payload))
        self.assertNotIn("D", host.active_seats)
        self.assertEqual(host.state.priority_player, "C")
        self.assertEqual(host.state.pending_decision.kind, "priority")
        self.assertIsNone(self.submit(payload))

    def test_wrong_resume(self):
        payload = self.offer("other")
        before = authoritative_state_hash(self.host.state)
        self.assertIsNone(self.submit(payload))
        self.assertEqual(before, authoritative_state_hash(self.host.state))

    def test_trigger_exit(self):
        from quorune.model import StackItem
        from quorune.trigger_processing import begin_pending_trigger_batch, enqueue_trigger_batch

        host = self.host
        enqueue_trigger_batch(host, [
            StackItem("id" + ref, ref, "triggered_ability", "D", ref)
            for ref in ("S98", "S99")
        ])
        self.assertTrue(begin_pending_trigger_batch(host))
        payload = dict(decision_id=host.state.pending_decision.decision_id, confirm_concede=True)
        self.assertIsNotNone(self.submit(payload))
        self.assertFalse(host.state.pending_trigger_batches)
        self.assertFalse(host.state.stack)
        self.assertIsNone(self.submit(payload))

    def test_active_exit(self):
        from quorune.turn_history import record_committed_land_play, last_turn_action_count

        host = self.host
        seat = host.state.active_player
        record_committed_land_play(host, seat, "land-incarnation")
        host.state.priority_player = seat
        host.permissions.issue(
            kind="replacement.order", role="pilot", actors=[seat], allowed_actions=["choose"],
            payload_by_actor={seat: {}},
            continuation=dict(priority_seat=seat, priority_action="activate",
                              replacement_resume_kind="mana_payment"),
        )
        payload = dict(decision_id=host.state.pending_decision.decision_id, confirm_concede=True)
        self.assertIsNotNone(self.submit(payload, seat))
        self.assertEqual(last_turn_action_count(host.state, seat, "land_played"), 1)
        host.turn_steps._visit_departed_turn_boundary(seat)
        self.assertEqual(last_turn_action_count(host.state, seat, "land_played"), 0)
