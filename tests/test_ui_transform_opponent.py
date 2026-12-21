"""Authenticated controller choices during Moonmist's simultaneous transformation."""

from contextlib import ExitStack
import unittest

from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.record import authoritative_state_hash
from quorune.rules.transform_opponent_designation import current_transform_opponent
import test_transform_opponent_designation as native


def build_transform_opponent_scene(stack):
    class SessionFixture(native.TransformOpponentDesignationTests):
        """Keep the native database alive for this room."""

    SessionFixture.setUpClass()
    stack.callback(SessionFixture.tearDownClass)
    scene = SessionFixture()
    game = scene.session(1431001)
    for seat in "AB":
        source = scene.fixture(game, seat=seat, ref=seat + "91")
        scene.assert_closed(game, source)
    moonmist = scene.add(game.engine, "Moonmist", zone="hand", ref="A92")
    scene.ready(game, {"C": 1, "G": 1})
    scene.assert_closed(game, moonmist)
    scene.cast(game, "A", moonmist)
    scene.assertEqual("permanent.transform_opponent", scene.resolve(game).kind)
    return game


class TransformOpponentServiceTests(unittest.TestCase):
    def test_controllers_designate_in_order_before_both_faces_change(self):
        with ExitStack() as stack:
            game = build_transform_opponent_scene(stack)
            service = GameService(game)
            viewers = ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")
            for seat, target in (("A", "C"), ("B", "D")):
                actor = "pilot:" + seat
                packet = service.observe(actor, full=True)
                decision = packet["decision"]
                self.assertEqual("permanent.transform_opponent", decision["kind"])
                self.assertEqual(seat + "91", decision["ctx"]["card"])
                self.assertEqual([] if seat == "A" else [{"card": "A91", "opponent": "C"}],
                                 decision["ctx"]["previous_opponents"])
                action, = decision["legal_actions"]
                field, = action["form"]["fields"]
                self.assertEqual("choice", field["name"])
                self.assertCountEqual([s for s in "ABCD" if s != seat],
                                      [option["value"] for option in field["options"]])
                for viewer in viewers:
                    other = service.observe(viewer, full=True)
                    if viewer != actor:
                        self.assertIsNone(other["decision"])
                    for controller in "AB":
                        source, = other["state"]["players"][controller]["bf"]
                        self.assertEqual("Trial Envoy", source["n"])

                def request(choice, suffix):
                    return CommandEnvelope.from_mapping({
                        "protocol_version": PROTOCOL_VERSION, "game_id": game.state.game_id,
                        "command_id": "transform-" + seat + "-" + suffix, "decision_id": decision["id"],
                        "action_id": action["id"], "capability": decision["cap"],
                        "expected_view_revision": packet["view_revision"], "choices": {"choice": choice},
                    })

                before = authoritative_state_hash(game.state)
                for principal, choice in (("pilot:D", target), ("spectator", target), (actor, seat)):
                    rejected = service.command(request(choice, principal), principal=principal)
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                command = request(target, "accept")
                receipt = service.command(command, principal=actor)
                self.assertTrue(receipt.ok, receipt.summary)
                retry = service.command(command, principal=actor)
                self.assertTrue(retry.ok and retry.replayed)
                self.assertEqual(receipt.event_ids, retry.event_ids)

            for controller, target in (("A", "C"), ("B", "D")):
                card, = [c for c in game.state.cards.values() if c.ref == controller + "91"]
                self.assertEqual((1, target), (card.transform_count, current_transform_opponent(card)))
                for viewer in viewers:
                    source, = service.observe(viewer, full=True)["state"]["players"][controller]["bf"]
                    self.assertEqual((card.ref, "Trial Rival"), (source["id"], source["n"]))
