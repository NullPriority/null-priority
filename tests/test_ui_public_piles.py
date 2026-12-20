"""NP-FX-004. Ordered partitions, empty pile selection and actual graveyard arrivals."""

import json
import unittest

from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from test_public_library_piles import PublicLibraryPileFixture


class PublicPileServiceTests(PublicLibraryPileFixture, unittest.TestCase):
    def answer(self, service, seat, stage, control, **choices):
        principal = "pilot:" + seat
        packet = service.observe(principal, full=True)
        decision = packet["decision"]
        self.assertEqual((seat, "public_library_piles", stage),
                         (decision["actor"], decision["ctx"]["operation"], decision["ctx"]["stage"]))
        action, = [row for row in decision["legal_actions"] if row["action"] == "choose"]
        field, = action["form"]["fields"]
        self.assertEqual((control, [field["name"]]), (field["control"], list(choices)))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            observation = service.observe(viewer, full=True)
            if viewer != principal:
                self.assertIsNone(observation["decision"])
            self.assertNotIn("hidden-pile-neighbor", json.dumps(observation))
        command = CommandEnvelope.from_mapping({
            "protocol_version": PROTOCOL_VERSION, "game_id": service.session.state.game_id,
            "command_id": "public-pile-" + stage, "decision_id": decision["id"],
            "action_id": action["id"], "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"], "choices": choices,
        })
        receipt = service.command(command, principal=principal)
        self.assertTrue(receipt.ok, receipt.summary)
        self.assertFalse(receipt.replayed)
        retry = service.command(command, principal=principal)
        self.assertTrue(retry.ok and retry.replayed)
        self.assertEqual(receipt.event_ids, retry.event_ids)
        self.assertEqual(receipt.state_revision, service.session.state.revision)
        return decision["ctx"], field

    def split(self, count, size, take):
        game, spell, cards, hidden, _ = self.scene(4043200 + size, count=count, neighbor=count == 5)
        self.announce(game, spell, cards)
        self.resolve(game)
        service = GameService(game)
        refs = [card.ref for card in cards]
        self.answer(service, "A", "choose_opponent", "select", opponent="C")
        piles = {"first": refs[:size], "second": refs[size:]}
        _, field = self.answer(service, "C", "divide", "ordered_partition", piles=piles)
        self.assertEqual({"first", "second"}, set(field["partitions"]))
        self.assertCountEqual(refs, [row["value"] for row in field["options"]])
        # Rebuild the service from the verified record at the choice barrier.
        service = GameService(self.replay(game, load=True))
        ctx, field = self.answer(service, "A", "choose_pile", "select", pile=take)
        self.assertEqual(piles, ctx["piles"])
        self.assertEqual(["first", "second"], [option["value"] for option in field["options"]])
        if not piles[take]:
            self.assertIn(take.capitalize() + " pile — empty", ctx["prompt"])
        remainder = piles["second" if take == "first" else "first"]
        graveyard_top = list(reversed(remainder))
        if len(remainder) > 1:
            _, field = self.answer(service, "A", "order_graveyard", "refs", graveyard_order=graveyard_top)
            self.assertTrue(field["ordered"])
            self.assertCountEqual(remainder, [option["value"] for option in field["options"]])
        restored = GameService(self.replay(service.session, load=True))
        owner = restored.observe("pilot:A", full=True)["state"]["players"]["A"]
        self.assertCountEqual(piles[take], [card["id"] for card in owner["hand"] if card["id"] in refs])
        public = restored.observe("spectator", full=True)["state"]["players"]["A"]
        self.assertEqual([spell.ref, *graveyard_top], [card["id"] for card in reversed(public["gy"])])
        self.assertEqual(int(hidden is not None), public["lib_n"])
        events = restored.event_page("spectator", limit=200)["events"]
        self.assertNotIn("hidden-pile-neighbor", json.dumps(events))
        for code in ("library.piles.reveal", "library.piles.divide"):
            self.assertEqual(1, sum(row["code"] == code for row in events))

    def test_choose_empty_first(self):
        self.split(5, 0, "first")

    def test_choose_empty_second(self):
        self.split(5, 5, "second")

    def test_three_and_two(self):
        self.split(5, 3, "first")

    def test_short_library(self):
        self.split(3, 2, "second")


def build_public_piles_scene(stack):
    """Stop a registered Fact or Fiction at the opponent-selection decision."""
    class Scene(PublicLibraryPileFixture, unittest.TestCase):
        pass

    stack.callback(Scene.doClassCleanups)
    Scene.setUpClass()
    stack.callback(Scene.tearDownClass)
    fixture = Scene()
    game, spell, cards, *_ = fixture.scene(4043205, neighbor=True)
    fixture.announce(game, spell, cards)
    fixture.resolve(game)
    fixture.stage(game, "A", "choose_opponent", "opponent")
    return game
