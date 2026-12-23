"""Life-bearing Madness price and multiplayer greatest-power receipt."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class MadnessSacrificeLifeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='sacrifice.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'graveyard-permanent-type-activation-cards.json',
            'madness-sacrifice-life-cards.json',
            'targeted-library-exile-cards.json',
        ),
        deck_name='Sacrifice',
        land='Generic Bound Plains',
    )

    def test_paid_madness_gains_only_the_largest_committed_power(self):
        game = self.session(807165)
        door = self.add(game.engine, "Matzalantli, the Great Door // The Core", ref="door")
        door.active_face = "Matzalantli, the Great Door"
        source = self.add(game.engine, "Shadowgrange Archfiend", zone="hand")
        small = self.add(game.engine, "Grizzly Bears", seat="B", ref="small")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="one")
        second = self.add(game.engine, "Grizzly Bears", seat="C", ref="two")
        first.counters["+1/+1"] = 1
        second.counters["+1/+1"] = 3
        for card in (door, source, small, first, second):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"B": 1, "C": 2})
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        activation, = [row["id"] for row in actions if row["id"].startswith("activate:door:")]
        self.assertTrue(game.act("pilot:A", {"action_id": activation}).ok)
        self.assertIsNotNone(self.resolve(game))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [source.ref]})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "cast"})
        self.assertEqual(32, game.state.players["A"].life)
        for seat, selected in (("B", first), ("C", second)):
            pending = self.resolve(game)
            self.assertEqual(("choice.apnap", [seat]), (pending.kind, pending.actors))
            self.assertNotIn(small.ref, pending.payload_by_actor[seat]["options"])
            result = game.act("pilot:" + seat, {"action_id": "choose", "cards": [selected.ref]})
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["A"].life)
        self.assertEqual("battlefield", game.state.cards[small.object_id].zone)
        for selected in (first, second):
            self.assertEqual("graveyard", game.state.cards[selected.object_id].zone)
        self.replay(game, load=True)
