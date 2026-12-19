"""CR 608.2d live offers use the existing optional draw and counter owners."""

import unittest
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.drawing.restrictions import DrawPermission
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.optional_draw import OptionalDrawHandler


class ResolutionOfferTests(DamageReplacementPipelineBase):
    def test_empty_library_draw_is_offered_unless_prohibited(self):
        from test_prevention_immediate_sequencing import PreventionImmediateSequencingTests

        session = self.session(60824133)
        engine = session.engine
        fixture = PreventionImmediateSequencingTests()
        fixture.db = self.db
        _, item, _ = fixture._stack_program(engine, "A")
        zones = session.state.players["A"].zones
        while zones["library"]:
            card = session.state.cards[zones["library"].pop()]
            card.zone = "hand"
            zones["hand"].append(card.object_id)
        effect = {"op": "offer_draw", "player": "A", "count": 1}
        handler = OptionalDrawHandler()
        before = authoritative_state_hash(engine.state)
        context = engine._semantic_choice_context(item, "A", effect)
        self.assertEqual(("draw", "decline"), handler.prepare(effect, context).request.choice.legal_values)

        def restricted(host, seat):
            return DrawPermission(seat, 1, 1, ("limit",)) if seat == "A" else DrawPermission(seat, 0)

        with patch("quorune.semantic_choices.engine_coordination.current_draw_permission", restricted):
            context = engine._semantic_choice_context(item, "A", effect)
            result = handler.prepare(effect, context)
        self.assertIsNone(result.request)
        self.assertIsNotNone(result.auto_continue)
        self.assertEqual(before, authoritative_state_hash(engine.state))


class UntargetedAllocationTests(unittest.TestCase):
    def test_two_counters_split_atomically_across_players_and_replay(self):
        from test_source_counter_distribution import DONOR, SHROUDED, SourceCounterDistributionTests

        class DistributionFixture(SourceCounterDistributionTests):
            pass

        fixture = DistributionFixture()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        game = fixture.session(60824134)
        donor = fixture.add(game.engine, DONOR)
        donor.counters["+1/+1"] = 2
        own = fixture.add(game.engine, "Grizzly Bears", ref="first")
        other = fixture.add(game.engine, SHROUDED, seat="B", ref="second")
        fixture.upkeep(game, donor, other)
        self.assertEqual("semantic.choice", fixture.resolve(game).kind)
        self.assertEqual([], game.state.stack[-1].targets)
        for amounts in ((0, 2), (2, 1), (True, 1), (-1, 3)):
            fixture.reject(game, "A", {"action_id": "choose", "counter_allocation": {
                own.ref: amounts[0], other.ref: amounts[1],
            }})
            self.assertEqual((2, 0, 0), fixture.counts(game, donor, own, other))
        game = fixture.replay(game, load=True)
        fixture.submit(game, "A", counter_allocation={other.ref: 1, own.ref: 1})
        self.assertIsNone(fixture.resolve(game))
        self.assertEqual((0, 1, 1), fixture.counts(game, donor, own, other))
        fixture.replay(game, load=True)
