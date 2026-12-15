"""Life-bearing Madness price and multiplayer greatest-power receipt."""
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
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "sacrifice.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "graveyard-permanent-type-activation-cards.json",
            "madness-sacrifice-life-cards.json", "targeted-library-exile-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Sacrifice", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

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
        self.prepare(game, mana={"B": 1, "C": 2})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        activation, = [row["id"] for row in actions if row["id"].startswith("activate:door:")]
        self.assertTrue(game.act("pilot:A", {"action_id": activation}).ok)
        self.assertIsNotNone(self.resolve(game))
        result = game.act("pilot:A", {"action_id": "choose", "cards": [source.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "cast"})
        self.assertTrue(result.ok, result.summary)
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
