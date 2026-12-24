"""Contrary payment witnesses for CR 702.66, 702.74 and 702.76."""

import unittest

import test_casting_payment_keywords as payment
import test_fixed_public_alternative_costs as public
from quorune.record import authoritative_state_hash


class KeywordPaymentBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        payment.CastingPaymentKeywordRuntimeTests.setUpClass()
        cls.addClassCleanup(payment.CastingPaymentKeywordRuntimeTests.tearDownClass)

    def test_delve_cannot_replace_a_colored_symbol_or_reuse_a_card(self):
        fixture = payment.CastingPaymentKeywordRuntimeTests()
        session = fixture.session(70266091)
        engine = session.engine
        spell, _ = fixture.add_real_card(session, "Gurmag Angler")
        refs = fixture.graveyard_cards(engine, 7, exclude_refs=(spell.ref,))
        foreign = next(card for card in engine.state.cards.values()
                       if card.owner == "A" and card.zone == "library")
        engine.move_card(foreign.object_id, "graveyard", log=False)
        pool = engine.state.players["B"].mana_pool
        pool.clear()
        pool["C"] = 1

        def reject(selected):
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(payment.CastProposalError):
                payment.build_cast_proposal(
                    engine,
                    payment.CastProposalRequest.from_submission(
                        "B", {"card": spell.ref, "delve_cards": list(selected)}
                    ),
                )
            self.assertEqual(before, authoritative_state_hash(engine.state))

        reject(refs[:6])
        pool.clear()
        pool["B"] = 1
        reject(refs)
        reject((*refs[:5], refs[0]))
        reject((*refs[:5], foreign.ref))
        reject(refs[:5])
        engine._cast("B", {"card": spell.ref, "delve_cards": list(refs[1:])})
        self.assertEqual("stack", spell.zone)
        self.assertEqual("graveyard", foreign.zone)
        by_ref = {card.ref: card.zone for card in engine.state.cards.values()}
        self.assertEqual(["graveyard"] + ["exile"] * 6, [by_ref[ref] for ref in refs])

    def test_evoke_entry_depends_on_the_chosen_payment_not_available_mana(self):
        fixture = payment.CastingPaymentKeywordRuntimeTests()
        for evoke in (True, False):
            with self.subTest(evoke=evoke):
                session = fixture.session(70274091, players=2)
                engine = session.engine
                spell, _ = fixture.add_real_card(session, "Walker of the Grove")
                engine.state.players["B"].mana_pool.update({"C": 6, "G": 2})
                submission = {"card": spell.ref}
                if evoke:
                    submission["cost_option"] = "evoke"
                engine._cast("B", submission)
                self.assertEqual("stack", spell.zone)
                engine.state.pending_decision = None
                engine.state.priority_player = None
                engine._prepare_stack_resolution()
                self.assertEqual("battlefield", spell.zone)
                self.assertEqual(
                    [(spell.object_id, "B")] if evoke else [],
                    [(item.source_object_id, item.controller) for item in engine.state.stack
                     if item.semantic_key == "builtin:sacrifice-source"],
                )
                if evoke:
                    engine.state.pending_decision = None
                    engine.state.priority_player = None
                    engine._prepare_stack_resolution()
                    self.assertEqual("graveyard", spell.zone)

    def test_prowl_requires_one_matching_damage_event_not_a_join_across_events(self):
        fixture = public.FixedPublicAlternativeCostConditionTests()
        marker = public.COMBAT_DAMAGE_HISTORY_MARKER

        def hit(actor, *types):
            return public.TurnHistoryEvent(
                "player_damaged", actor=actor, target="D", amount=1,
                types=(*types, "creature"),
            )

        unrelated = (
            hit("C", marker, "rogue"),
            hit("A", marker, "warrior"),
            hit("A", "faerie"),
        )
        for events, expected in (
            ((), False),
            (unrelated, False),
            ((*unrelated, hit("A", marker, "faerie")), True),
            ((hit("A", marker, "rogue"), *unrelated), True),
        ):
            with self.subTest(events=events):
                fixture.assert_condition(
                    public.FixedPublicAlternativeConditionKind.PROWL, events, expected=expected
                )
