import unittest
from types import SimpleNamespace

import test_closure273_consent as consent
import test_repair276_hidden as hidden
from quorune.model import Event
from quorune.permissions import CapabilityManager, PermissionDenied
from quorune.projection import StateProjector


class WireTests(consent.LocalConsentTests):
    test_private_ordered_shortening = None
    test_refusal_stale_ticket_and_unanimity = None

    async def send(self, seat, op, **kwargs):
        return await self.actor.loop_shortcut("pilot:" + seat, {"pass_review": op, **kwargs})

    async def test_wire(self):
        rev = self.game.state.revision
        parts = [{"count": 2, "body": [{"count": 1, "body": list("ABCD")}]}]
        with self.assertRaises(ValueError):
            await self.send("B", "offer", revision=rev, parts=parts)
        await self.send("A", "offer", revision=rev, parts=parts)
        expired = (await self.send("B", "poll"))["review"]
        self.assertEqual({"status": "declined"}, await self.send("B", "vote", review=expired, prefix=None))
        await self.send("A", "offer", revision=rev, parts=parts)
        self.assertIsNone(await self.send("C", "poll"))
        key = (await self.send("B", "poll"))["review"]
        for seat, prefix, token in (("C", "ABCDABCD", key), ("B", "AB", key), ("B", "ABCDABCD", expired)):
            with self.assertRaises(ValueError):
                await self.send(seat, "vote", review=token, prefix=list(prefix))
        for seat, prefix, stop in (("B", "ABCDABCD", 5), ("C", "ABCDA", 2), ("D", "AB", None)):
            prompt = await self.send(seat, "poll")
            self.assertEqual(list(prefix), prompt["prefix"])
            await self.send(seat, "vote", review=key, prefix=list(prefix), stop=stop)
        self.writer.save.assert_not_called()
        self.assertTrue((await self.send("C", "poll"))["replacement"])
        with self.assertRaises(ValueError):
            await self.send("C", "replace", review=key, response={"action_id": "pass"})
        choice = {"action_id": "concede", "choices": {"confirm_concede": True}}
        self.assertEqual({"status": "committed"}, await self.send("C", "replace", review=key, response=choice))
        self.writer.save.assert_called_once()
        with self.assertRaises(ValueError):
            await self.send("C", "replace", review=key, response=choice)


class SearchTests(hidden.ElectionTests):
    test_retained_election_integrity = None

    def test_authority(self):
        game, _ = self.open_search(competing=True)
        manager = CapabilityManager(game.state)
        principal, = game.pending_principals()
        grant = manager.capability_for(principal)
        self.assertEqual("A", grant.actor)
        for field in ("actor", "payer"):
            with self.assertRaises(PermissionDenied):
                manager.authorize(token=grant.token, principal=principal, action="choose", payload={field: "C"})
        self.assertFalse(grant.consumed)
        grant.role = "admin"
        self.assertIsNone(manager.capability_for(principal))
        grant.role = "pilot"
        self.assertIs(grant, manager.capability_for(principal))


class VisibilityTests(unittest.TestCase):
    def test_repair279_permissions_VisibilityTests_outside(self):
        view = object.__new__(StateProjector)
        view.state = SimpleNamespace(players={"A": None, "B": None})
        event = Event(1, 1, 1, "A", "", "", "A", "decision.response", "", {}, ["A"])
        self.assertTrue(view._event_visible(event, "pilot:B", {"A", "B"}))
        for zone in ("outside", "outside_game"):
            event.details["from"] = zone
            self.assertFalse(view._activity_event_visible(event, "pilot:B", {"A", "B"}))
            self.assertTrue(view._activity_event_visible(event, "pilot:A", {"A"}))
