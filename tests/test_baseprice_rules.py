"""CR 118.6 and 118.6a. Exercise current-version quotes and actual taxed payment."""

from dataclasses import replace
import unittest
from unittest.mock import patch

import test_global_alternative_costs as fixtures


class BasePriceTests(unittest.TestCase):
    fixture = fixtures.GlobalAlternativeCostTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_absent_price_and_printed_zero_diverge_before_tax(self):
        fixture = self.fixture()
        game = fixture.session(2413210)
        host = game.engine
        card = fixture.add(host, "Ancestral Vision", zone="hand")
        fixture.add(host, "Sphere of Resistance")
        fixture.prepare(game, mana={"C": 1})
        fixture.checkpoint(game)
        self.assertEqual(([], False), host._compiled_printed_cost_options("A", card, x_value=None, hint=False))
        self.assertIsNone(fixture.cast_row(game, card))
        fixture.reject(game, {"action_id": "cast:" + card.ref, "targets": ["A"],
                              "pay": "manual", "payment": {"C": 1}})
        self.assertEqual("hand", card.zone)
        record = host.card_record(card)
        lookup = host.card_record
        with patch.object(host, "card_record", side_effect=lambda current:
                          replace(record, mana_cost="{0}") if current is card else lookup(current)):
            options, has_x = host._compiled_printed_cost_options("A", card, x_value=None, hint=False)
        self.assertFalse(has_x)
        self.assertEqual([0], [sum(option["requirements"].values()) for option in options])

    def test_substituted_base_still_pays_tax_and_replays_privately(self):
        fixture = self.fixture()
        game = fixture.session(2413211)
        fixture.add(game.engine, "Omniscience")
        fixture.add(game.engine, "Sphere of Resistance")
        card = fixture.add(game.engine, "Ancestral Vision", zone="hand")
        private = fixture.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        fixture.prepare(game, mana={"G": 1})
        fixture.checkpoint(game)
        grant, = fixture.grant_options(game, card)
        self.assertEqual(1, grant["requirements"]["GENERIC"])
        fixture.reject(game, {"action_id": "cast:" + card.ref, "targets": ["A"],
                              "cost_option": grant["id"], "pay": "manual", "payment": {}})
        fixture.cast(game, card, {"G": 1}, ["A"], grant=True)
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        game = fixture.replay(game, load=True)
        self.assertIsNone(fixture.resolve(game))
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        fixture.private_replay(game, private)
