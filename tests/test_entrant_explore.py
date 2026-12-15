"""An original entrant explores for its current or last controller."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class EntrantExploreTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "entrant-explore.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "entrant-explore-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original entrant explores", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_path_of_discovery_tracks_the_entrant_and_its_last_controller(self):
        for index, (steal, leaves) in enumerate(((False, False), (True, False), (True, True))):
            with self.subTest(steal=steal, leaves=leaves):
                game = self.session(60367900 + index)
                source = self.add(game.engine, "Path of Discovery")
                entrant = self.add(game.engine, "Grizzly Bears", zone="hand", ref="original-explorer")
                idle = self.add(game.engine, "Grizzly Bears", ref="other-creature")
                theft = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                tops = {seat: self.add(game.engine, "Grizzly Bears", seat=seat, zone="library", ref=f"explore-top-{seat}")
                        for seat in "AB"}
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "G": 1})
                game.state.players["B"].mana_pool.update({"C": 3, "R": 2})
                game.state.players["C"].mana_pool["U"] = 1
                self.checkpoint(game)
                self.cast_for(game, "A", entrant)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                if steal:
                    self.cast_for(game, "B", theft, [entrant.ref])
                    self.resolve_top(game)
                    self.assertEqual("B", game.state.cards[entrant.object_id].controller)
                if leaves:
                    self.cast_for(game, "C", bounce, [entrant.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[entrant.object_id].zone)
                game = self.replay(game, load=True)
                actor = "B" if steal else "A"
                other = "A" if steal else "B"
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
                self.assertEqual(tops[actor].ref, pending.payload_by_actor[actor]["card"]["id"])
                self.assertEqual(0 if leaves else 1, game.state.cards[entrant.object_id].counters.get("+1/+1", 0))
                self.assertFalse(game.state.cards[idle.object_id].counters)
                game = self.replay(game, load=True)
                result = game.act("pilot:" + actor, {"action_id": "choose", "choice": "graveyard"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[tops[actor].object_id].zone)
                self.assertEqual("library", game.state.cards[tops[other].object_id].zone)
                self.replay(game, load=True)
