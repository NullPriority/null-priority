from copy import deepcopy
import json

import test_closure273_consent as consent
import test_search_control_duration as searches
from quorune.library_search_control import CONTROL_FIELD, FIND_FIELD, pending_library_search_control
from quorune.loop_consent import OfferPasses, ReviewPasses, VotePasses, ReplacePass
from quorune.permissions import CapabilityManager
from quorune.record import authoritative_state_hash


class BallotTests(consent.LocalConsentTests):
    test_private_ordered_shortening = None
    test_refusal_stale_ticket_and_unanimity = None

    async def test_preserve_shortened_ballot(self):
        before = authoritative_state_hash(self.game.state)
        ticket = await self.review("pilot:A", self.offer)
        with self.assertRaises(ValueError):
            await self.review("pilot:B", VotePasses(ticket, None, 1))
        await self.review("pilot:B", VotePasses(ticket, self.offer.parts, 1))
        for seat in "CD":
            with self.assertRaises(ValueError):
                await self.review("pilot:A", OfferPasses(self.offer.revision, ("A",)))
            self.assertEqual(("A",), await self.review("pilot:" + seat, ReviewPasses(ticket)))
            await self.review("pilot:" + seat, VotePasses(ticket, ("A",)))
        with self.assertRaises(ValueError):
            await self.review("pilot:A", self.offer)
        with self.assertRaises(ValueError):
            await self.review("pilot:B", ReplacePass(ticket, {"action_id": "pass"}))
        self.writer.save.assert_not_called()
        self.assertEqual(before, authoritative_state_hash(self.game.state))
        choice = ReplacePass(ticket, {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertEqual("committed", await self.review("pilot:B", choice))
        self.writer.save.assert_called_once()
        self.fixture.replay(self.game, load=True)

    async def test_no_proxy_ballot(self):
        stats = self.game.state.players["D"].stats
        stats["turn_controlled_by"] = "C"
        with self.assertRaises(ValueError):
            await self.review("pilot:A", OfferPasses(self.offer.revision, ("A",)))
        del stats["turn_controlled_by"]
        ticket = await self.review("pilot:A", self.offer)
        self.assertEqual("declined", await self.review("pilot:B", VotePasses(ticket, None)))
        self.writer.save.assert_not_called()


class ElectionTests(searches.InheritedNativeFixture, searches.unittest.TestCase):
    setUpClass = classmethod(searches.SearchDurationTests.setUpClass.__func__)
    scene = searches.SearchDurationTests.scene
    prepare_cast = searches.SearchDurationTests.prepare_cast
    chooses = searches.SearchDurationTests.chooses
    open_search = searches.SearchDurationTests.open_search

    def test_retained_election_integrity(self):
        game, found = self.open_search(competing=True)
        principal, = game.pending_principals()
        self.chooses(game, principal.removeprefix("pilot:"), [found["A"].ref])
        game = self.replay(game, load=True)
        state = game.state
        original = state.pending_decision
        self.assertIsNotNone(pending_library_search_control(state, original, "A"))
        for case in ("schema", "duplicate", "options", "audience"):
            with self.subTest(case=case):
                decision = state.pending_decision = deepcopy(original)
                election = decision.continuation[FIND_FIELD]
                if case == "schema":
                    election["search"][CONTROL_FIELD]["schema_version"] = True
                elif case == "duplicate":
                    election["find_refs"] *= 2
                elif case == "options":
                    decision.payload_by_actor["A"]["options"].reverse()
                else:
                    decision.payload_by_actor["C"] = {"found_card": found["A"].ref}
                self.assertIsNone(pending_library_search_control(state, decision, "A"))
                self.assertIsNone(CapabilityManager(state).capability_for(principal))
                self.assertNotIn(found["A"].ref, json.dumps(game.packet("pilot:C", full=True)))
