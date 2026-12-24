"""CR 113.2b, 113.6d and 113.6f. Source permissions are separate from prices."""

from dataclasses import replace
import unittest

import test_casting_activation_metadata as zones
import test_fixed_public_alternative_costs as prices
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.casting.alternative_costs import with_fixed_public_alternative_costs
from quorune.rules.casting_additional_costs import FixedSacrificeAdditionalCost
from quorune.semantic_runtime.casting_activation_metadata import (
    compiled_self_zone_cast_permission, intrinsic_zone_cast_permissions,
)


class SelfAuthorityTests(unittest.TestCase):
    fixture = zones.SelfZoneCastPermissionRuntimeTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_graveyard_authority_is_discoverable_everywhere_but_usable_only_in_origin(self):
        fixture = self.fixture()
        engine = fixture.session(2413201).engine
        crawler = fixture.card(engine, "B", "Gravecrawler")
        zombie = fixture.card(engine, "B", "Wight of the Reliquary")
        engine.move_card(crawler.object_id, "graveyard", log=False)
        crawler = engine.state.cards[crawler.object_id]
        self.assertFalse(compiled_self_zone_cast_permission(engine, "B", crawler))
        engine.move_card(zombie.object_id, "battlefield", controller="B", log=False)
        self.assertTrue(compiled_self_zone_cast_permission(engine, "B", crawler))
        self.assertFalse(compiled_self_zone_cast_permission(engine, "A", crawler))
        for zone in ("outside", "command", "hand", "library", "exile", "battlefield", "stack"):
            with self.subTest(zone=zone):
                view = replace(crawler, zone=zone)
                grants = intrinsic_zone_cast_permissions(engine, view)
                self.assertEqual(["graveyard"], [grant.source_zone for grant in grants])
                self.assertFalse(compiled_self_zone_cast_permission(engine, "B", view))


class PriceCompositionTests(unittest.TestCase):
    fixture = prices.FixedPublicAlternativeCostRuntimeTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_public_alternative_still_requires_the_single_sacrifice(self):
        fixture = self.fixture()
        game = fixture.session(2413202, players=3)
        card = fixture.add_card(game, name="Alternative Avatar", ref="alt-avatar")
        host = game.engine
        host.state.players["A"].mana_pool.update(dict.fromkeys("WUBRG", 1))
        cost = FixedSacrificeAdditionalCost("sacrifice_cards", ObjectQuerySpec(
            zones=("battlefield",), controller="$actor", types_any=("creature",), known_to_actor=True,
        )).to_descriptor()
        schema = {"additional_costs": [cost]}
        combined = with_fixed_public_alternative_costs(host, card, schema, suppress_source_costs=False)
        self.assertEqual([cost], combined["additional_costs"])
        self.assertEqual(["plain-alternative-ab1"], [row["id"] for row in combined["alternate_costs"]])
        self.assertIsNone(with_fixed_public_alternative_costs(host, card, combined, suppress_source_costs=False))
        self.assertEqual(schema, with_fixed_public_alternative_costs(host, card, schema, suppress_source_costs=True))
        from quorune.rules.casting.costs import _apply_additional_costs

        def quote(refs):
            return _apply_additional_costs(
                host, "A", card, dict(combined["alternate_costs"][0]), combined["additional_costs"],
                {"sacrifice_cards": refs}, hint=False, choice_schema={},
                spend_context=host._spell_mana_spend_context("Creature"), exclude_sources={card.object_id},
            )

        self.assertFalse(quote([]))
        victim = fixture.add_card(game, name="Alternative Avatar", ref="payment", zone="battlefield")
        self.assertFalse(quote([card.ref]))
        self.assertTrue(quote([victim.ref]))
        self.assertEqual("battlefield", victim.zone)
        self.assertEqual("hand", card.zone)

    def test_lost_public_ability_invalidates_existing_quote(self):
        from quorune.rules.casting.alternative_costs import validate_public_alternative
        from quorune.record import authoritative_state_hash

        fixture = self.fixture()
        game = fixture.session(2413203, players=4)
        card = fixture.add_card(game, name="Alternative Avatar", ref="stale-ability",
                                zone="command", is_commander=True)
        host = game.engine
        host.state.players["A"].mana_pool.update(dict.fromkeys("WUBRG", 1))
        fixture.prepare_main(game)
        quote, = with_fixed_public_alternative_costs(
            host, card, {}, suppress_source_costs=False,
        )["alternate_costs"]
        before = authoritative_state_hash(game.state)
        validate_public_alternative(host, "A", card, quote)
        self.assertEqual(before, authoritative_state_hash(game.state))
        fixture.remove_all_abilities(host, card)
        after = authoritative_state_hash(game.state)
        with self.assertRaises(ValueError):
            validate_public_alternative(host, "A", card, quote)
        self.assertEqual(after, authoritative_state_hash(game.state))
