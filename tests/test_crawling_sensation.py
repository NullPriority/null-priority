"""First land arrival is tracked by graveyard owner across source changes."""
import scenario_protocol_fixture as scenario
from types import SimpleNamespace
import unittest

import test_crawling_infestation as fixture
from inherited_composition_fixture import InheritedNativeFixture
from quorune.native_rules import native


class CrawlingSensationTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixture.OwnTurnCreatureArrivalNativeTests.setUpClass.__func__)

    def test_first_owner_batch_uses_earliest_incarnation(self):
        rows = [SimpleNamespace(actor=seat, types=(kind,), object_incarnation=ref)
                for seat, kind, ref in (("B", "land", "b"), ("A", "creature", "c"),
                                        ("A", "land", "a"), ("A", "land", "d"))]
        self.assertTrue(native.first_owned_land_batch(rows, "A", [{"logical_id": "d"}, {"logical_id": "a"}]))
        self.assertFalse(native.first_owned_land_batch(rows, "A", [{"logical_id": "d"}]))
        self.assertFalse(native.first_owned_land_batch(rows, "B", [{"logical_id": "a"}]))
        self.assertTrue(native.first_owned_land_batch(rows[-1:], "A", [{"logical_id": "d"}]))

    def test_two_land_batches_per_owner_off_turn_and_replay(self):
        game = self.session(53889003)
        sources = {s: self.add(game.engine, "Crawling Sensation", seat=s, ref=f"sensation-{s}") for s in "AB"}
        spells = [self.add(game.engine, fixture.MILL, seat=s, zone="hand", ref=f"mill-{i}")
                  for i, s in enumerate("AABB")]
        for source in sources.values():
            self.assert_closed(game, source)
        scenario.prepare_checkpoint(self, game)
        for spell, seat, count in zip(spells, "AABB", (1, 0, 1, 0), strict=True):
            self.cast_for(game, seat, spell)
            self.resolve_top(game)
            for owner, source in sources.items():
                self.assertEqual(count if seat == owner else 0, self.trigger_count(game, source))
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
        self.assertCountEqual(["A", "B"], [card.controller for card in game.state.cards.values()
                                          if card.is_token and card.printed_name == "Insect Token"])
        self.replay(game, load=True)
