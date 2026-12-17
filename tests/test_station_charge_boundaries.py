"""Station threshold integration with live costs, characteristics and replay."""

import unittest

from station_symbol_fixture import StationSymbolFixture
from quorune.rules.station_symbols import compiled_station_symbols
from quorune.station import station_cost_choice


class StationBoundaryTests(StationSymbolFixture, unittest.TestCase):
    def assert_dormant(self, session, card):
        data = session.engine._effective_card_data(card)
        self.assertIn("artifact", data["type_line"].casefold())
        self.assertIn("spacecraft", data["type_line"].casefold())
        self.assertNotIn("creature", data["type_line"].casefold())
        self.assertIsNone(data["power"])
        self.assertIsNone(data["toughness"])

    def test_hand_stack_battlefield_and_return_to_hand_recompute_both_stats(self):
        s = self.session(722410)
        ship = self.add(s.engine, "Galvanizing Sawship", zone="hand")
        worker = self.add(s.engine, "Centaur Courser")
        bounce = self.add(s.engine, "Unsummon", seat="B", zone="hand")
        self.add(s.engine, "Island", seat="B")
        self.assert_closed(s, ship)
        self.ready(s, {"C": 5, "R": 1})
        self.assert_dormant(s, ship)
        self.cast(s, "A", ship)
        self.assertEqual("stack", s.state.cards[ship.object_id].zone)
        self.assert_dormant(s, s.state.cards[ship.object_id])
        self.settle(s)
        self.assert_dormant(s, s.state.cards[ship.object_id])
        self.station(s, ship, worker)
        live = s.state.cards[ship.object_id]
        self.assertEqual(3, live.counters["charge"])
        self.assertEqual((6, 5), tuple(s.engine._numeric_stat(live.object_id, k) for k in ("power", "toughness")))
        self.assertTrue({"flying", "haste"} <= s.engine._combat_keywords(live))
        self.cast(s, "B", bounce, [ship.ref])
        self.settle(s)
        s = self.replay(s, load=True)
        returned = s.state.cards[ship.object_id]
        self.assertEqual("hand", returned.zone)
        self.assertEqual({}, returned.counters)
        self.assert_dormant(s, returned)
        self.private(s)

    def test_two_symbols_share_one_source_but_keep_distinct_memberships(self):
        s = self.session(722411)
        ship = self.add(s.engine, "Lumen-Class Frigate")
        other = self.add(s.engine, "Grizzly Bears")
        opponent = self.add(s.engine, "Grizzly Bears", seat="B", ref="other-controller")
        first = self.add(s.engine, "Llanowar Elves")
        second = self.add(s.engine, "Gigantosaurus")
        third = self.add(s.engine, "Ornithopter")
        ship.counters.update({"charge": 1, "time": 12})
        self.assert_closed(s, ship)
        self.ready(s, {})
        spec = compiled_station_symbols(s.engine, ship)
        lower, upper = spec.symbols
        self.assertEqual((2, None, None), (lower.minimum, lower.power, lower.toughness))
        self.assertEqual((12, 3, 5), (upper.minimum, upper.power, upper.toughness))
        self.assertTrue(lower.semantic_keys)
        self.assertTrue(set(lower.semantic_keys).isdisjoint(upper.semantic_keys))
        self.assertEqual(("flying", "lifelink"), upper.keywords)
        self.assert_dormant(s, ship)
        self.assertEqual(2, s.engine._numeric_stat(other.object_id, "power"))
        self.station(s, ship, first)
        self.assertEqual(2, s.state.cards[ship.object_id].counters["charge"])
        self.assert_dormant(s, s.state.cards[ship.object_id])
        self.assertEqual(3, s.engine._numeric_stat(other.object_id, "power"))
        self.assertEqual(2, s.engine._numeric_stat(opponent.object_id, "power"))
        self.station(s, ship, second)
        live = s.state.cards[ship.object_id]
        self.assertEqual(13, live.counters["charge"])
        types, subtypes, _ = s.engine._type_parts(s.engine._effective_card_data(live)["type_line"])
        self.assertTrue({"artifact", "creature"} <= types)
        self.assertIn("spacecraft", subtypes)
        self.assertEqual((3, 5), tuple(s.engine._numeric_stat(live.object_id, k) for k in ("power", "toughness")))
        self.assertTrue({"flying", "lifelink"} <= s.engine._combat_keywords(live))
        self.assertEqual(3, s.engine._numeric_stat(other.object_id, "power"))
        self.assertEqual(2, s.engine._numeric_stat(opponent.object_id, "power"))
        # The native Station cost still exists above the top threshold.
        self.assertEqual(1, sum(station_cost_choice(a) is not None for a in s.engine._activated_abilities(live)))
        self.station(s, ship, third, pending=True)
        s = self.replay(s, load=True)
        self.assertEqual(13, s.state.cards[ship.object_id].counters["charge"])
        self.settle(s)
        self.assertEqual(14, s.state.cards[ship.object_id].counters["charge"])
        self.assertEqual(12, s.state.cards[ship.object_id].counters["time"])
        self.private(s)
        self.replay(s, load=True)
