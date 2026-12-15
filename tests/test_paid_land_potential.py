"""CR 106.7. The original activation pays its cost even without a productive land."""

import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.land_mana_potential import LandManaPotential, LandPotentialActivatedManaSpec
from quorune.record import authoritative_state_hash


class PaidLandPotentialTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "paid-land-potential-cards.json"

    def test_paid_land_potential_cost_empty_set_and_replay(self):
        for productive in (False, True):
            with self.subTest(productive=productive):
                game = self.session(106708 + int(productive))
                source = self.add(game.engine, "Horizon of Progress")
                if productive:
                    self.add(game.engine, "Wastes").tapped = True
                self.add(game.engine, "Mountain", seat="B")
                self.assert_closed(game, source)
                self.prepare(game, mana={})
                self.checkpoint(game)
                ability, = [a for a in game.engine._activated_abilities(source) if a.mana_ability]
                action = f"activate:{source.ref}:{ability.ability_id}"
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": action, "mana_choice": "R"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                life = game.state.players["A"].life
                self.play(game, action, **({"mana_choice": "C"} if productive else {}))
                self.assertEqual(life - 1, game.state.players["A"].life)
                self.assertEqual(int(productive), sum(game.state.players["A"].mana_pool.values()))
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.replay(game, load=True)

    def test_automatic_payment_charges_one_life_and_ignores_mirrored_tap(self):
        game = self.session(106710)
        source = self.add(game.engine, "Horizon of Progress")
        self.add(game.engine, "Plains").tapped = True
        spell = self.add(game.engine, "Generic Bound Body", zone="hand")
        self.prepare(game, mana={})
        self.checkpoint(game)
        life = game.state.players["A"].life
        self.play(game, "cast:" + spell.ref, pay="auto")
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_life_price_is_part_of_the_pinned_scope(self):
        spec = LandPotentialActivatedManaSpec(0, LandManaPotential.CONTROLLED_TYPES_PAY_LIFE)
        ability = spec.to_activated_ability()
        self.assertEqual(1, ability.life_payment)
        for price in (0, 2):
            with self.assertRaises(ValueError):
                type(ability).from_dict({**ability.to_dict(), "life_payment": price})
