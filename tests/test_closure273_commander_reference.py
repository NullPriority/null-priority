import scenario_protocol_fixture as scenario
import unittest
from copy import copy

from tests import test_meld_pair as meld
from quorune.commander import (
    casting_commander, current_commander_objects, owned_commander_characteristics,
)


class ReferenceTests(meld.InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(meld.MeldPairTests.setUpClass.__func__)
    start = meld.MeldPairTests.start
    offers = meld.MeldPairTests.offers
    activate_meld = meld.MeldPairTests.activate_meld

    def test_designated_half(self):
        for index in (0, 1):
            game = self.session(9033020 + index)
            root = self.add(game.engine, meld.SOURCE)
            other = self.add(game.engine, meld.PARTNER)
            designated = (root, other)[index]
            designated.is_commander = True
            designated.commander_designation_id = "commander:A:2"
            self.start(game, root, other)
            self.activate_meld(game, root)
            self.assertIsNone(self.resolve(game))
            game = self.replay(game, load=True)
            carrier, = current_commander_objects(game.state, "A", zone="battlefield")
            self.assertEqual(root.object_id, carrier.object_id)
            self.assertEqual(meld.RESULT, game.engine._effective_card_data(carrier)["name"])
            self.assertFalse(list(current_commander_objects(game.state, "B", zone="battlefield")))
            carrier.is_commander = False
            with self.assertRaises(ValueError):
                list(current_commander_objects(game.state, "A"))

    def test_spell_reference(self):
        game = self.session(9033041)
        leader, = current_commander_objects(game.state, "A", zone="command")
        self.assertFalse(game.engine._controls_commander("A"))
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        self.cast_for(game, "A", leader)
        game = self.replay(game, load=True)
        spell = game.state.stack[-1]
        card = casting_commander(game.state, spell)
        self.assertEqual(leader.object_id, card.object_id)
        self.assertIsNone(casting_commander(game.state, copy(spell)))
        self.assertFalse(game.engine._controls_commander("A"))
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(casting_commander(game.state, spell))
        game.engine.change_control(card.object_id, "B")
        self.assertTrue(game.engine._controls_commander("B"))
        self.assertFalse(game.engine._controls_commander("A"))
        game.state.cards[card.object_id].phased_out = True
        self.assertFalse(game.engine._controls_commander("B"))

    def test_current_power(self):
        game = self.session(9033051)
        leader, = current_commander_objects(game.state, "A")
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        self.cast_for(game, "A", leader)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        game.state.cards[leader.object_id].counters["+1/+1"] = 2
        from quorune.object_query import exact_numeric_characteristic
        data, = owned_commander_characteristics(game.engine, "A")
        self.assertEqual(4, exact_numeric_characteristic(game.state.cards[leader.object_id], data, "power"))
        for zone in ("hand", "library"):
            game = self.session(9033052)
            leader, = current_commander_objects(game.state, "A")
            zones = game.state.players["A"].zones
            zones["command"].remove(leader.object_id)
            leader.zone = zone
            leader.known_to = [] if zone == "library" else ["A"]
            leader.revealed_to = []
            zones[zone].append(leader.object_id)
            data, = owned_commander_characteristics(game.engine, "A")
            self.assertEqual(2, int(data["power"]))
            for seat in ("B", "C", "D"):
                view = game.packet("pilot:" + seat, full=True)["state"]
                self.assertNotIn(leader.ref, str(view))
                self.assertNotIn(leader.object_id, str(view))
