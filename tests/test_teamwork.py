"""Teamwork declaration and payment contracts pending keyword admission."""

from dataclasses import replace
import unittest

import test_global_alternative_costs as fixtures
from quorune.record import authoritative_state_hash
from quorune.rules.activation_costs import FixedTapCostCandidate
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration


class TeamworkTests(unittest.TestCase):
    fixture = fixtures.GlobalAlternativeCostTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_ordered_payment_rechecks_power_controller_taps_and_identity(self):
        fixture = self.fixture()
        game = fixture.session(2413215)
        host = game.engine
        spell = fixture.add(host, "Lightning Bolt", zone="hand")
        first = fixture.add(host, "Walking Corpse", ref="first")
        second = fixture.add(host, "Walking Corpse", ref="second")
        dragon = fixture.add(host, "Volcanic Dragon", ref="dragon")
        other = fixture.add(host, "Volcanic Dragon", seat="C", ref="other")
        fixture.prepare(game, mana={"R": 1})

        def declare(*cards):
            return TeamworkDeclaration(5, True, tuple(
                FixedTapCostCandidate(card.object_id, card.ref, card.logical_object_id) for card in cards
            ))

        payment = declare(dragon, first)
        self.assertEqual(["dragon", "first"], [c.ref for c in payment.payment(host, "A", spell)])
        stale = replace(payment.identities[0], logical_object_id="stale")
        before = authoritative_state_hash(game.state)
        for invalid in (declare(first, second), declare(dragon, dragon), declare(first, other),
                        replace(payment, identities=(stale, payment.identities[1]))):
            with self.assertRaises(ValueError):
                invalid.payment(host, "A", spell)
            self.assertEqual(before, authoritative_state_hash(game.state))
        dragon.tapped = True
        with self.assertRaises(ValueError):
            payment.payment(host, "A", spell)
        dragon.tapped = False
        self.assertTrue(payment.declared)
        self.assertEqual((dragon.ref, first.ref), tuple(c.ref for c in payment.payment(host, "A", spell)))

    def test_decline_forbids_payment_and_conditional_target(self):
        decline = TeamworkDeclaration(5, False, ())
        self.assertEqual((), decline.conditional_targets([], required=1))
        with self.assertRaises(ValueError):
            decline.conditional_targets(["B"], required=1)
        with self.assertRaises(ValueError):
            replace(decline, identities=(FixedTapCostCandidate("one", "ref", "original"),))
        announced = replace(decline, declared=True)
        self.assertEqual(("C",), announced.conditional_targets(["C"], required=1))
        with self.assertRaises(ValueError):
            announced.conditional_targets([], required=1)
