import unittest
from unittest.mock import Mock

import test_loop_shortcut as fixtures
from quorune.loop_consent import OfferPasses, RepeatPasses, ReplacePass, ReviewPasses, VotePasses
from quorune.record import authoritative_state_hash
from quorune.runtime import GameActor
from quorune.service import GameService


class LocalConsentTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.LoopShortcutTests.setUpClass()
        cls.addClassCleanup(fixtures.LoopShortcutTests.tearDownClass)
        cls.fixture = fixtures.LoopShortcutTests()

    def setUp(self):
        self.game = self.fixture.pass_table()
        self.writer = Mock(spec=["save"])
        self.actor = GameActor(GameService(self.game), persistence=self.writer)
        self.addAsyncCleanup(self.actor.close)
        self.review = self.actor.local_pass_review
        self.offer = OfferPasses(self.game.state.revision, (RepeatPasses(2, tuple("ABCD")),))

    async def test_private_ordered_shortening(self):
        before = authoritative_state_hash(self.game.state)
        ticket = await self.review("pilot:A", self.offer)
        for viewer in ("spectator", "pilot:C"):
            self.assertIsNone(await self.review(viewer, ReviewPasses(ticket)))
        with self.assertRaises(ValueError):
            await self.review("pilot:C", VotePasses(ticket, self.offer.parts))
        with self.assertRaises(ValueError):
            await self.review("pilot:B", VotePasses(ticket, ("A",)))
        await self.review("pilot:B", VotePasses(ticket, self.offer.parts, 5))
        self.assertEqual(tuple("ABCDA"), await self.review("pilot:C", ReviewPasses(ticket)))
        await self.review("pilot:C", VotePasses(ticket, tuple("ABCDA"), 2))
        choice = ReplacePass(ticket, {"action_id": "concede", "choices": {"confirm_concede": True}})
        with self.assertRaises(ValueError):
            await self.review("pilot:C", choice)
        self.assertEqual("replacement", await self.review("pilot:D", VotePasses(ticket, ("A", "B"))))
        with self.assertRaises(ValueError):
            await self.review("pilot:B", choice)
        with self.assertRaises(ValueError):
            await self.review("pilot:C", ReplacePass(ticket, {"a": "p"}))
        self.assertEqual(before, authoritative_state_hash(self.game.state))
        self.writer.save.assert_not_called()
        self.assertEqual("committed", await self.review("pilot:C", choice))
        self.assertFalse(self.game.state.players["C"].in_game)
        self.writer.save.assert_called_once()
        self.fixture.replay(self.game, load=True)

    async def test_refusal_stale_ticket_and_unanimity(self):
        with self.assertRaises(ValueError):
            await self.review("pilot:B", self.offer)
        with self.assertRaises(ValueError):
            await self.review("pilot:A", OfferPasses(self.offer.revision, ("A", "D")))
        old = await self.review("pilot:A", self.offer)
        self.assertEqual("declined", await self.review("pilot:B", VotePasses(old, None)))
        ticket = await self.review("pilot:A", OfferPasses(self.offer.revision, ("A", "B")))
        with self.assertRaises(ValueError):
            await self.review("pilot:B", VotePasses(old, self.offer.parts))
        for seat in "BCD":
            self.writer.save.assert_not_called()
            await self.review("pilot:" + seat, VotePasses(ticket, ("A", "B")))
        self.assertEqual("C", self.game.state.priority_player)
        with self.assertRaises(ValueError):
            await self.review("pilot:A", self.offer)
        self.writer.save.assert_called_once()
        self.fixture.replay(self.game, load=True)
