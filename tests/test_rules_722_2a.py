"""Station box ordering, zone boundaries and activation after animation."""
from types import SimpleNamespace
import unittest

import station_symbol_fixture as station_fixtures
from quorune.semantic_runtime.station_symbols import StationSymbolsHandler
from quorune.station_symbol_model import StationSymbolSpec, StationSymbolsSpec


class StationBandTests(unittest.TestCase):
    def test_ordered_boxes_revert_without_losing_earlier_grants(self):
        spec = StationSymbolsSpec((
            StationSymbolSpec(3, 2, 4, ("flying",)),
            StationSymbolSpec(6, 7, 8, ("haste",)),
        ))
        context = SimpleNamespace(source_object_id="ship", source_logical_object_id="first",
                                  source_timestamp=1, component_id="symbols", source_counters={})
        for charge, keywords, pairs in (
            (2, [], []),
            (3, ["flying"], [(2, 4)]),
            (5, ["flying"], [(2, 4)]),
            (6, ["flying", "haste"], [(2, 4), (7, 8)]),
            (7, ["flying", "haste"], [(2, 4), (7, 8)]),
            (3, ["flying"], [(2, 4)]),
            (0, [], []),
        ):
            with self.subTest(charge=charge):
                context.source_counters = {"charge": charge, "energy": 10}
                effects = StationSymbolsHandler().lower(spec.descriptor(), context)
                operations = [op for effect in effects for op in effect.operations]
                self.assertEqual(keywords, [op.value for op in operations if op.op == "add_ability"])
                self.assertEqual(pairs, [tuple(op.value) for op in operations if op.op == "set_power_toughness"])
                self.assertEqual([("Creature",)] if pairs else [],
                                 [tuple(op.value) for op in operations if op.op == "add_types"])


class StationZoneTests(station_fixtures.StationSymbolFixture, unittest.TestCase):
    def test_unconditional_station_after_animation_and_absent_stats_off_field(self):
        game = self.session(7222001)
        engine = game.engine
        ship = self.add(engine, "Galvanizing Sawship", zone="hand")
        grave = self.add(engine, "Galvanizing Sawship", zone="graveyard", ref="fallen-ship")
        first = self.add(engine, "Centaur Courser")
        second = self.add(engine, "Grizzly Bears")
        self.ready(game, {"C": 5, "R": 1})

        def absent(source, zone):
            card = game.state.cards[source.object_id]
            self.assertEqual(zone, card.zone)
            values = engine._effective_card_data(card)
            self.assertEqual((None, None), (values["power"], values["toughness"]))

        absent(grave, "graveyard")
        absent(ship, "hand")
        self.cast(game, "A", ship)
        absent(ship, "stack")
        self.settle(game)
        absent(ship, "battlefield")
        self.station(game, ship, first)
        self.assertEqual(3, game.state.cards[ship.object_id].counters["charge"])
        self.station(game, ship, second)
        current = game.state.cards[ship.object_id]
        self.assertEqual(5, current.counters["charge"])
        values = engine._effective_card_data(current)
        self.assertIn("artifact", values["type_line"].casefold())
        self.assertIn("creature", values["type_line"].casefold())
        self.assertEqual((6, 5), tuple(engine._numeric_stat(current.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.assertIn("flying", engine._combat_keywords(current))
        self.replay(game, load=True)
