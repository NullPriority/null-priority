"""CR 121.2d through a native Giant match and authenticated service commands."""

import unittest

from common import keep_all
from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.drawing import QueuedDraw, begin_draw_batch
from quorune.record import authoritative_state_hash, checkpoint_envelope
import test_repair275_integrated_opening as opening


class TeamDrawOrderTests(unittest.TestCase):
    def setUp(self):
        fixture = opening.PrivateOpening()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        game = self.game = fixture.start(auto_pass_empty_priority=False)
        keep_all(game)
        for _ in range(6):
            if game.state.started:
                break
            principal, = game.pending_principals()
            offer = game.packet(principal, full=True)["decision"]
            self.assertEqual("opening.hand", offer["kind"])
            choice = offer["ctx"]["options"][0]["id"]
            result = game.act(principal, {"action_id": "choose", "opening_action": choice})
            self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.started)
        self.assertEqual("priority", game.state.pending_decision.kind)
        # Place a simultaneous effect draw at a quiet boundary. Use the live
        # coordinator and the match's actual teams, without editing any grants.
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        begin_draw_batch(engine, tuple(QueuedDraw(seat, 1, "Shared draw") for seat in "ABCD"))
        game.initial_checkpoint = checkpoint_envelope(game.state)
        game.commands.clear()
        game.decisions.clear()
        self.service = GameService(game)

    def offer(self, members):
        actor = "pilot:" + members[0]
        packet = self.service.observe(actor, full=True)
        decision = packet["decision"]
        self.assertEqual("draw.team_order", decision["kind"])
        self.assertEqual(list(members), decision["ctx"]["players"])
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            if principal != actor:
                self.assertIsNone(self.service.observe(principal, full=True)["decision"])
        action, = decision["legal_actions"]
        self.assertEqual("order", action["id"])
        field, = action["form"]["fields"]
        self.assertEqual(("order", "refs", True, 2, 2),
                         (field["name"], field["control"], field["ordered"], field["minimum"], field["maximum"]))
        self.assertEqual([{"value": seat, "label": "Seat " + seat} for seat in members], field["options"])

        def command(sequence, request_id):
            return CommandEnvelope.from_mapping({
                "protocol_version": PROTOCOL_VERSION,
                "game_id": self.game.state.game_id,
                "command_id": request_id,
                "decision_id": decision["id"],
                "action_id": action["id"],
                "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"],
                "choices": {"order": list(sequence)},
            })
        return command

    def test_private_order_rejects_intrusion_and_draws_in_reverse_once(self):
        first = self.offer("AB")
        before = authoritative_state_hash(self.game.state)
        for principal, sequence in (("pilot:B", "BA"), ("spectator", "BA"), ("pilot:A", "AA"),
                                    ("pilot:A", "AC"), ("pilot:A", "B")):
            with self.subTest(principal=principal, sequence=sequence):
                request = first(sequence, "team-denied-" + principal + "-" + sequence)
                receipt = self.service.command(request, principal=principal)
                self.assertFalse(receipt.ok)
                self.assertEqual(before, authoritative_state_hash(self.game.state))
        cursor = self.game.state.event_sequence
        accepted = self.service.command(first("BA", "first-order"), principal="pilot:A")
        self.assertTrue(accepted.ok, accepted.summary)
        second = self.offer("CD")
        self.assertFalse(any(event.code == "card.draw" and event.event_id > cursor for event in self.game.state.events))
        final = second("DC", "second-order")
        accepted = self.service.command(final, principal="pilot:C")
        self.assertTrue(accepted.ok, accepted.summary)
        retried = self.service.command(final, principal="pilot:C")
        self.assertTrue(retried.ok and retried.replayed)
        self.assertEqual(accepted.event_ids, retried.event_ids)
        public = self.service.event_page("spectator", after=cursor)["events"]
        self.assertEqual(list("BADC"), [row["actor"] for row in public if row["code"] == "card.draw"])
        self.assertFalse(any(row["code"] == "card.draw.private" for row in public))
