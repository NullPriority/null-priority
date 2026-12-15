"""Triggered entry rewards and rechecks through the Commander action path."""
import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_spree_mode_costs as spree

KIN = "Littjara Kinseekers"
OLIVIA = "Olivia, Mobilized for War"


class EntrantRewardTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = spree.SpreeModeCostRuntimeTests.session
    add = spree.SpreeModeCostRuntimeTests.add
    checkpoint = spree.SpreeModeCostRuntimeTests.checkpoint
    replay = spree.SpreeModeCostRuntimeTests.replay
    assert_closed = spree.SpreeModeCostRuntimeTests.assert_closed
    prepare = spree.SpreeModeCostRuntimeTests.prepare
    resolve = spree.SpreeModeCostRuntimeTests.resolve
    cast = spree.TieredModeCostNativeTests.cast

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        db = Path(cls.temp.name) / 'entry.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
                                ROOT/'tests/fixtures/entrant-rewards.json'], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Entries", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                              DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_shared_type(self):
        game = self.session(63661)
        self.add(game.engine, "Llanowar Elves")
        self.add(game.engine, "Elvish Mystic")
        kin = self.add(game.engine, KIN, zone="hand")
        self.assert_closed(game, kin)
        self.prepare(game, mana={"U": 1, "C": 3})
        self.checkpoint(game)
        self.cast(game, kin, cost_option="normal", pay="auto")
        self.resolve(game)
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.choice", decision["kind"])
        top, = decision["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertNotIn(top, json.dumps(game.packet("pilot:B", full=True)))
        action = game.act("pilot:A", {"action_id": "choose", "cards": {"top": [], "bottom": [top]}})
        self.assertTrue(action.ok, action.summary)
        self.assertEqual(top, game.state.cards[game.state.players["A"].zones["library"][0]].ref)
        self.replay(game)
        self.assertEqual(1, game.state.cards[kin.object_id].counters.get("+1/+1"))

    def test_discard(self):
        game = self.session(63662)
        olivia = self.add(game.engine, OLIVIA)
        body = self.add(game.engine, "Savannah Lions", zone="hand")
        self.assert_closed(game, olivia)
        self.prepare(game, mana={"W":1})
        self.checkpoint(game)
        self.cast(game, body, cost_option="normal", pay="auto")
        self.resolve(game)
        decision = game.packet("pilot:A", full=True)["decision"]
        schema = decision["legal_actions"][0]["choice_schema"]
        self.assertEqual((0, 1), (schema["minimum"], schema["maximum"]))
        cost = schema["legal_refs"][0]
        self.assertNotIn(cost, json.dumps(game.packet("pilot:B", full=True)))
        action = game.act("pilot:A", {"action_id": "choose", "cards": [cost]})
        self.assertTrue(action.ok, action.summary)
        self.assertIn(cost, [game.state.cards[i].ref for i in game.state.players["A"].zones["graveyard"]])
        current = game.state.cards[body.object_id]
        self.assertEqual(1, current.counters.get("+1/+1"))
        self.assertIn("haste", game.engine._combat_keywords(current))
        subtypes = lambda: {s.casefold() for s in game.engine._effective_type_parts(game.state.cards[body.object_id])[1]}
        self.assertTrue({"vampire", "cat"} <= subtypes())
        for _ in range(80):
            if game.state.active_player != "A":
                break
            command = {"action_id": "pass"}
            if game.state.pending_decision.kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            result = game.act(game.pending_principals()[0], command)
            self.assertTrue(result.ok, result.summary)
        self.assertNotEqual("A", game.state.active_player)
        current = game.state.cards[body.object_id]
        self.assertEqual(1, current.counters["+1/+1"])
        self.assertNotIn("haste", game.engine._combat_keywords(current))
        self.assertTrue({"vampire", "cat"} <= subtypes())
        self.replay(game)

    def test_no_common_type(self):
        game = self.session(63663)
        self.add(game.engine, "Savannah Lions")
        self.add(game.engine, "Elvish Mystic")
        self.add(game.engine, "Llanowar Elves", seat="B")
        kin = self.add(game.engine, KIN, zone="hand")
        self.prepare(game, mana={"U": 1, "C": 3})
        self.cast(game, kin, cost_option="normal", pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[kin.object_id].counters)

    def test_decline(self):
        game = self.session(63664)
        self.add(game.engine, OLIVIA)
        body = self.add(game.engine, "Savannah Lions", zone="hand")
        self.prepare(game, mana={"W": 1})
        self.cast(game, body, cost_option="normal", pay="auto")
        self.resolve(game)
        action = game.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(action.ok, action.summary)
        current = game.state.cards[body.object_id]
        self.assertFalse(current.counters)
        self.assertNotIn("haste", game.engine._combat_keywords(current))

    def pass_to_entry_trigger(self, game):
        for _ in range(8):
            if len(game.state.stack) == 1 and game.state.stack[0].kind == "triggered_ability":
                return
            response = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(response.ok, response.summary)
        self.fail("No entry trigger")

    def test_intervening_condition_rechecked(self):
        game = self.session(63665)
        elf = self.add(game.engine, "Llanowar Elves")
        self.add(game.engine, "Elvish Mystic")
        kin = self.add(game.engine, KIN, zone="hand")
        self.prepare(game, mana={"U": 1, "C": 3})
        self.cast(game, kin, cost_option="normal", pay="auto")
        self.pass_to_entry_trigger(game)
        game.engine.move_card(elf.object_id, "exile", reason="lost the third Elf")
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[kin.object_id].counters)

    def test_departed_entrant_can_still_pay_but_receives_nothing(self):
        game = self.session(63666)
        self.add(game.engine, OLIVIA)
        lion = self.add(game.engine, "Savannah Lions", zone="hand")
        self.prepare(game, mana={"W": 1})
        self.cast(game, lion, cost_option="normal", pay="auto")
        self.pass_to_entry_trigger(game)
        game.engine.move_card(lion.object_id, "exile", reason="respond to entry")
        self.resolve(game)
        options = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        cost = options["legal_refs"][0]
        result = game.act("pilot:A", {"action_id": "choose", "cards": [cost]})
        self.assertTrue(result.ok, result.summary)
        self.assertIn(cost, [game.state.cards[i].ref for i in game.state.players["A"].zones["graveyard"]])
        self.assertFalse(game.state.cards[lion.object_id].counters)
