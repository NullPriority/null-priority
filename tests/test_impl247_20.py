"""Cast declaration and source revalidation before reserving any payment."""
from dataclasses import replace
import unittest

import test_fixed_public_alternative_costs as prices
import test_turn_cast_grants as grants
import test_slicer_native as slicer
from quorune.record import authoritative_state_hash
from quorune.rules.action_proposals import freeze_json, thaw_json
from quorune.rules.casting.commit import _revalidate_cast_announcement
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal


class CastCommitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for fixture in (prices.FixedPublicAlternativeCostRuntimeTests, grants.TurnCastGrantTests, slicer.SlicerNativeTests):
            fixture.setUpClass()
            cls.addClassCleanup(fixture.tearDownClass)

    def quote(self, game, response):
        request = CastProposalRequest.from_submission("A", response)
        proposal = build_cast_proposal(game.engine, request)
        before = authoritative_state_hash(game.state)
        _revalidate_cast_announcement(game.engine, proposal, response)
        self.assertEqual(before, authoritative_state_hash(game.state))
        return proposal

    def reject(self, game, proposal, response, reason):
        before = authoritative_state_hash(game.state)
        with self.assertRaises(CastProposalError) as rejected:
            _revalidate_cast_announcement(game.engine, proposal, response)
        self.assertEqual(reason, rejected.exception.reason)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_public_price_requires_its_declared_exile_selection(self):
        fixture = prices.FixedPublicAlternativeCostRuntimeTests()
        game = fixture.session(2472001, players=4)
        spell, first, second = [
            fixture.add_card(game, name="Alternative Exile Insight", ref=ref)
            for ref in ("INSIGHT", "BLUE1", "BLUE2")
        ]
        fixture.prepare_main(game)
        response = {"card": spell.ref, "pay": "auto", "cost_option": "plain-alternative-ab1",
                    "exile_cards": [first.ref, second.ref]}
        proposal = self.quote(game, response)
        for field, multiplier in (("additional_costs", 0), ("selected_additional_costs", 0),
                                  ("selected_additional_costs", 2)):
            with self.subTest(field=field, multiplier=multiplier):
                details = thaw_json(proposal.details)
                details["selected_cost_option"][field] *= multiplier
                self.reject(game, replace(proposal, details=freeze_json(details)), response,
                            "stale_public_alternative")
        action = fixture.cast_action(game.engine, spell)
        result = game.act("pilot:A", {"action_id": action["id"],
                                     **{k: v for k, v in response.items() if k != "card"}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["stack", "exile", "exile"], [c.zone for c in (spell, first, second)])

    def test_graveyard_bestow_cannot_borrow_second_provider_after_quote(self):
        fixture = grants.TurnCastGrantTests()
        game = fixture.session(2472002)
        danitha = fixture.add(game.engine, "Danitha, New Benalia's Light")
        body = fixture.add(game.engine, "Generic Bound Body")
        dryad = fixture.add(game.engine, "Leafcrown Dryad", zone="graveyard")
        fixture.prepare(game, mana={"C": 3, "G": 1})
        fixture.checkpoint(game)
        option, = fixture.grants(game, dryad)
        response = {"card": dryad.ref, "from": "graveyard", "cost_option": option["id"],
                    "pay": "manual", "payment": {"C": 3, "G": 1}, "targets": [body.ref]}
        proposal = self.quote(game, response)
        game.engine.move_card(danitha.object_id, "graveyard", log=False)
        fixture.add(game.engine, "Danitha, New Benalia's Light", ref="second-danitha")
        self.reject(game, proposal, response, "stale_bestow_grant")

    def test_bestow_loses_independent_graveyard_permission_before_payment(self):
        fixture = grants.TurnCastGrantTests()
        game = fixture.session(2472004)
        body = fixture.add(game.engine, "Generic Bound Body")
        dryad = fixture.add(game.engine, "Leafcrown Dryad", zone="graveyard")
        dryad.annotations["cast_from"] = ["graveyard"]
        private = fixture.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        fixture.prepare(game, mana={"C": 3, "G": 1})
        fixture.checkpoint(game)
        option, = [o for o in fixture.options(game, dryad) if o["id"] == "bestow"]
        response = {"card": dryad.ref, "from": "graveyard", "cost_option": option["id"],
                    "pay": "manual", "payment": {"C": 3, "G": 1}, "targets": [body.ref]}
        proposal = self.quote(game, response)
        del dryad.annotations["cast_from"]
        self.reject(game, proposal, response, "stale_bestow_grant")
        dryad.annotations["cast_from"] = ["graveyard"]
        fixture.checkpoint(game)
        fixture.use(game, dryad, option, response["payment"], response["targets"])
        self.assertIsNone(fixture.resolve(game))
        self.assertEqual(body.object_id, game.state.cards[dryad.object_id].attached_to)
        fixture.private_replay(game, private)

    def test_converted_cast_requires_separate_exile_authority(self):
        fixture = slicer.SlicerNativeTests()
        game = fixture.session(2472005)
        card = fixture.add(game.engine, slicer.CARD, zone="exile", ref="exile-converted")
        card.annotations["cast_from"] = ["exile"]
        fixture.ready(game, card, mana={"C": 2, "R": 1})
        fixture.priority(game, "A")
        response = {"card": card.ref, "from": "exile", "face": slicer.BACK,
                    "cost_option": "more_than_meets_the_eye", "pay": "auto"}
        proposal = self.quote(game, response)
        self.assertEqual(slicer.BACK, proposal.face)
        del card.annotations["cast_from"]
        self.reject(game, proposal, response, "stale_exile_cast_permission")
        with self.assertRaises(CastProposalError) as denied:
            build_cast_proposal(game.engine, CastProposalRequest.from_submission("A", response))
        self.assertEqual("zone_permission", denied.exception.reason)
        card.annotations["cast_from"] = ["exile"]
        fixture.cast_face(game, card, converted=True)
        loaded = fixture.replay(game, load=True)
        self.assertEqual(slicer.BACK, fixture.current(loaded, card).active_face)

    def test_library_grant_rechecks_top_before_free_payment(self):
        fixture = grants.TurnCastGrantTests()
        game = fixture.session(2472003)
        fixture.add(game.engine, "One with the Multiverse")
        first = fixture.top(game, "Lightning Bolt", "initial-top")
        fixture.prepare(game, mana={"R": 1})
        fixture.checkpoint(game)
        option, = fixture.grants(game, first)
        response = {"card": first.ref, "from": "library", "cost_option": option["id"],
                    "pay": "manual", "payment": {}, "targets": ["B"]}
        proposal = self.quote(game, response)
        fixture.top(game, "Bonesplitter", "new-top")
        self.reject(game, proposal, response, "stale_turn_cast_grant")
