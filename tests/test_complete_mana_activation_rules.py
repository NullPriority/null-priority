"""Mana plan identity and resolved mirror production."""
import unittest

import test_exact_mana_families as families
from quorune.mana import ManaMode
from quorune.mana_ability_runtime import payable_mana_modes


class ProductionModeTests(unittest.TestCase):
    def test_tap_identity_survives_payment_merge(self):
        tap = ManaMode({"G": 1})
        other = ManaMode({"G": 1}, tap_source=False)
        for first, second in ((tap, other), (other, tap)):
            self.assertEqual((first, second), payable_mana_modes((first,), (second, first)))

    def test_replacement_provider_survives_payment_merge(self):
        ordinary = ManaMode({"G": 1})
        replaced = ManaMode({"G": 1}, land_mana_replacement_providers=("provider",))
        self.assertEqual((ordinary, replaced), payable_mana_modes((ordinary, replaced, ordinary)))
        self.assertEqual(ordinary.production_output(), replaced.production_output(frozenset({"provider"})))
        self.assertEqual((), payable_mana_modes((ManaMode({}),)))


class MirrorProductionTests(unittest.TestCase):
    fixtures = families.LandManaPotentialTests
    setUpClass = classmethod(fixtures.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.tearDownClass.__func__)
    register_fixture_cards_on_add = True
    session = fixtures.session
    add = fixtures.add
    ready = fixtures.ready
    checkpoint = fixtures.checkpoint
    offer = fixtures.offer
    reject = fixtures.reject
    act = fixtures.act
    replay = fixtures.replay

    def test_tapped_seed_and_undefined_stone_under_multiplier(self):
        for seeded in (False, True):
            with self.subTest(seeded=seeded):
                game = self.session(106_125_000 + int(seeded))
                stone = self.add(game.engine, "Fellwar Stone")
                self.add(game.engine, "Mana Reflection")
                self.add(game.engine, "Reflecting Pool", seat="B")
                self.add(game.engine, "Sol Ring", seat="C")
                if seeded:
                    forest = self.add(game.engine, "Forest", seat="B")
                    forest.tapped = True
                self.ready(game, stone, {})
                self.checkpoint(game)
                action = self.offer(game, stone)["id"]
                self.reject(game, action, mana_choice="R")
                self.assertFalse(game.state.cards[stone.object_id].tapped)
                self.act(game, action, **({"mana_choice": "G"} if seeded else {}))
                self.assertTrue(game.state.cards[stone.object_id].tapped)
                expected = {"G": 2} if seeded else {}
                pool = game.state.players["A"].mana_pool
                self.assertEqual(expected, {k: v for k, v in pool.items() if v})
                self.assertEqual([expected], [event.details["bundle"] for event in game.state.events
                                              if event.code == "mana.ability"])
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)
