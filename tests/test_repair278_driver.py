from unittest.mock import patch

import test_closure273_consent as consent
import test_repair276_hidden as hidden
from quorune.library_search_control import FIND_FIELD, pending_library_search_control
from quorune.loop_consent import PollPasses, ReplacePass, VotePasses
from quorune.loop_native_forecast import ObservedRepeatWitness
from quorune.record import authoritative_state_hash


class DriverTests(consent.LocalConsentTests):
    test_private_ordered_shortening = None
    test_refusal_stale_ticket_and_unanimity = None

    async def test_independent_pilots(self):
        await self.review("pilot:A", self.offer)
        for seat in "BCD":
            for other in set("ABCD") - {seat}:
                self.assertIsNone(await self.review("pilot:" + other, PollPasses()))
            principal = "pilot:" + seat
            prompt = await self.review(principal, PollPasses())
            self.assertFalse(prompt.replacement)
            self.assertEqual(tuple("ABCDABCD") if seat == "B" else ("A",), prompt.prefix)
            await self.review(principal, VotePasses(prompt.ticket, prompt.prefix, 1 if seat == "B" else None))
        self.assertIsNone(await self.review("pilot:D", PollPasses()))
        prompt = await self.review("pilot:B", PollPasses())
        self.assertTrue(prompt.replacement)
        self.writer.save.assert_not_called()
        response = {"action_id": "concede", "choices": {"confirm_concede": True}}
        self.assertEqual("committed", await self.review("pilot:B", ReplacePass(prompt.ticket, response)))
        self.assertIsNone(await self.review("pilot:B", PollPasses()))
        self.writer.save.assert_called_once()
        self.fixture.replay(self.game, load=True)

    async def test_install_rollback(self):
        def snapshot():
            return (authoritative_state_hash(self.game.state), len(self.game.commands),
                    len(self.game.decisions), self.game.record_status)

        before = snapshot()
        original = ObservedRepeatWitness.install

        def fail(witness, session):
            original(witness, session)
            raise ValueError("installation interrupted")

        ticket = await self.review("pilot:A", self.offer)
        vote = VotePasses(ticket, self.offer.parts)
        for seat in "BC":
            await self.review("pilot:" + seat, vote)
        with patch.object(ObservedRepeatWitness, "install", fail):
            with self.assertRaisesRegex(ValueError, "installation interrupted"):
                await self.review("pilot:D", vote)
        self.assertEqual(before, snapshot())
        self.assertIs(self.game.state, self.game.projector.state)
        self.writer.save.assert_not_called()
        self.assertIsNone(await self.review("pilot:D", PollPasses()))
        ticket = await self.review("pilot:A", self.offer)
        self.assertEqual("declined", await self.review("pilot:B", VotePasses(ticket, None)))


class SearchTests(hidden.ElectionTests):
    test_retained_election_integrity = None

    def test_resume_scope(self):
        game, found = self.open_search(competing=True)
        principal, = game.pending_principals()
        decision = game.state.pending_decision
        self.assertIsNotNone(pending_library_search_control(game.state, decision, "A"))
        decision.payload_by_actor["C"] = {}
        self.assertIsNone(pending_library_search_control(game.state, decision, "A"))
        del decision.payload_by_actor["C"]
        self.chooses(game, principal.removeprefix("pilot:"), [found["A"].ref])
        game = self.replay(game, load=True)
        decision = game.state.pending_decision
        response = decision.continuation[FIND_FIELD]["response"]
        original = response.copy()
        for key, value in (("actor", "D"), ("payer", "B"), ("action", "cast")):
            response[key] = value
            self.assertIsNone(pending_library_search_control(game.state, decision, "A"))
            response.clear()
            response.update(original)
            self.assertIsNotNone(pending_library_search_control(game.state, decision, "A"))
        payload = decision.payload_by_actor["A"]
        payload["options"][0]["label"] = "Wrong source"
        self.assertIsNone(pending_library_search_control(game.state, decision, "A"))
