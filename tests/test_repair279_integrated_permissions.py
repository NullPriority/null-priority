import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.loop_shortcut import LoopIntervention, LoopShortcut, _Proposal
from quorune.runtime import GameActor


class ExactTests(unittest.IsolatedAsyncioTestCase):
    def test_intervention(self):
        owner = LoopShortcut()
        session = SimpleNamespace(state=SimpleNamespace(active_seats=lambda: list("ABC")))
        proposal = owner.proposal = _Proposal(SimpleNamespace(proposer="A"), 1, 5, (1, None), ("B", "C"), ())
        key = {"id": proposal.id}
        with patch.object(LoopShortcut, "refresh"), patch.object(LoopShortcut, "_verify_intervention", return_value=None):
            owner.respond(session, "pilot:A", {**key, "repeat_count": 4}, exact_ballot=True)
            with self.assertRaises(ValueError):
                owner.respond(session, "pilot:B", {**key, "pass_repeats": 1, "approve_interval": True},
                              intervention=LoopIntervention(None, None), exact_ballot=True)
            self.assertEqual(({}, set(), "consent"), (proposal.responses, proposal.interval_voters, proposal.stage))
            for seat, count in (("B", 1), ("C", 4)):
                owner.respond(session, "pilot:" + seat, {**key, "pass_repeats": count}, exact_ballot=True)
            self.assertEqual(("executing", {"B": 1, "C": 4}), (proposal.stage, proposal.responses))

    async def test_repair279_integrated_permissions_ExactTests_overlap(self):
        actor = Mock()
        actor._bind_loop_certification_holds.return_value = {}
        actor.priority_window_holds = {}
        actor._pass_review = object(), Mock(), {}
        message = SimpleNamespace(pass_request=None, loop_response={"repeat_count": 3})
        with self.assertRaisesRegex(ValueError, "already pending"):
            await GameActor._handle_loop_shortcut(actor, message)
        message.loop_response = None
        self.assertIsNone(await GameActor._handle_loop_shortcut(actor, message))
        actor._run_loop_shortcut.assert_not_called()
