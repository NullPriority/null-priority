"""CR 106.7 and 605.3. Verify the complete price and the current color domain."""

from itertools import combinations
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.record import authoritative_state_hash


class DistinctAndLandOutputTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "distinct-and-land-output-cards.json"

    def offer(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [a for a in actions if a["id"].startswith(f"activate:{source.ref}:")]
        return offer

    def reject(self, game, offer, output):
        before = authoritative_state_hash(game.state)
        command = {"action_id": offer["id"], "pay": "auto", "mana_output": output}
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_paid_artifact_requires_two_distinct_colors_and_sacrifices_once(self):
        game = self.session(605703)
        globe = self.add(game.engine, "Guild Globe")
        self.assert_closed(game, globe)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        offer = self.offer(game, globe)
        bundles = [o["value"] for o in offer["choice_schema"]["mana_output"]["options"]]
        self.assertCountEqual(bundles, [dict.fromkeys(pair, 1) for pair in combinations("WUBRG", 2)])
        for output in ({"G": 2}, {"C": 1, "G": 1}, {"W": True, "U": 1}):
            self.reject(game, offer, output)
        self.play(game, offer["id"], mana_output={"B": 1, "R": 1}, pay="auto")
        pool = game.state.players["A"].mana_pool
        self.assertEqual((0, 1, 1), (pool.get("C", 0), pool["B"], pool["R"]))
        self.assertEqual("graveyard", game.state.cards[globe.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_mirror_reads_nonbasic_land_colors_but_not_colorless_or_opposing_lands(self):
        game = self.session(605704)
        source = self.add(game.engine, "Harvester Druid")
        source.acquired_control_turn_count = -1
        self.add(game.engine, "Yavimaya Coast").tapped = True
        self.add(game.engine, "Wastes")
        self.add(game.engine, "Mountain", seat="C")
        self.assert_closed(game, source)
        self.prepare(game, mana={})
        self.checkpoint(game)
        offer = self.offer(game, source)
        self.reject(game, offer, {"C": 1})
        self.reject(game, offer, {"R": 1})
        self.play(game, offer["id"], mana_choice="U")
        self.assertEqual(1, game.state.players["A"].mana_pool["U"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)
