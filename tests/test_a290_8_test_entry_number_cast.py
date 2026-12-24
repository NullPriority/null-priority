from __future__ import annotations
import unittest
import common
import test_entry_number_cast as fixtures
from inherited_composition_fixture import InheritedNativeFixture
from dataclasses import replace
from quorune.record import authoritative_state_hash


class EntryNumberCastTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = fixtures.EntryNumberCastTests.__dict__["setUpClass"]
    start = fixtures.EntryNumberCastTests.__dict__["start"]

    def test_stack_box_provenance_and_incarnation_without_trigger_admission(self):
        from types import SimpleNamespace
        from quorune.object_query import exact_numeric_characteristic
        from quorune.rules.spell_cast_events import (
            SpellCastEvent, SpellCastEventError, entry_number_cast_condition,
            opponent_cast_matches_entry_number,
        )

        game = self.session(2080306)
        game.state.config.semantic_policy = "trusted_only"
        self.add(game.engine, "Vedalken Orrery", seat="B")
        ship = self.add(game.engine, "Hearthhull, the Worldseed", seat="B", zone="hand")
        vehicle = self.add(game.engine, "Consulate Dreadnought", seat="B", zone="hand")
        for card in (ship, vehicle):
            self.assert_closed(game, card)
        self.start(game)

        def stats(card):
            data = game.engine._effective_card_data(card)
            return tuple(exact_numeric_characteristic(card, data, stat)
                         for stat in ("power", "toughness"))

        for original, subtype, mana, expected in (
            (ship, "spacecraft", 4, (None, None)),
            (vehicle, "vehicle", 1, (7, 11)),
        ):
            self.assertEqual(expected, stats(game.state.cards[original.object_id]))
            self.cast_for(game, "B", original)
            card = game.state.cards[original.object_id]
            self.assertEqual("stack", card.zone)
            self.assertEqual(expected, stats(card))
            cast = SpellCastEvent(
                schema_version=3, card_ref=card.ref, object_id=card.object_id,
                logical_object_id=card.logical_object_id, controller="B", owner="B",
                origin="hand", stack_ref=game.state.stack[-1].ref, types=("artifact",),
                subtypes=(subtype,), mana_value=mana, active_player="A",
                caster_spell_number=1 if mana == 4 else 2, kicked=False,
                has_x_cost=False, has_adventure=False,
                keywords=("station",) if mana == 4 else ("crew",),
            )
            source = SimpleNamespace(zone="battlefield", phased_out=False, controller="A",
                                     annotations={"chosen_number": "7"})

            def matches(event):
                return opponent_cast_matches_entry_number(
                    game.engine, entry_number_cast_condition(), event.to_context(), source,
                )

            before = authoritative_state_hash(game.state)
            self.assertEqual(subtype == "vehicle", matches(cast))
            source.annotations["chosen_number"] = str(mana)
            self.assertTrue(matches(cast))
            with self.assertRaisesRegex(SpellCastEventError, "original stack incarnation"):
                matches(replace(cast, logical_object_id="departed"))
            source.controller = "B"
            self.assertFalse(matches(cast))
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertIsNone(self.resolve(game))
            self.assertEqual((None, None), stats(game.state.cards[original.object_id]))
        self.replay(game, load=True)
