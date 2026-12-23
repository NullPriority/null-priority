"""First-nonland selection is independent of the actual spell cast limit."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CappedFirstNonlandExileTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="capped-first-nonland-exile.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "capped-first-nonland-exile-cards.json",
        ),
        deck_name="Capped first nonland",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_breaching_stops_at_first_nonland_and_casts_or_picks_it_up(self):
        for index, (name, choice) in enumerate((("Ulamog, the Ceaseless Hunger", None),
                                                ("Sol Ring", "decline"), ("Sol Ring", "cast"))):
            with self.subTest(name=name, choice=choice):
                game = self.session(60367980 + index)
                source = self.add(game.engine, "Breaching Dragonstorm", zone="hand")
                later = self.add(game.engine, "Grizzly Bears", zone="library", ref="later-nonland")
                first = self.add(game.engine, name, zone="library", ref="first-nonland")
                lands = [self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"early-land-{number}")
                         for number in range(2)]
                scenario.prepare_checkpoint(self, game, source, mana={"C": 5, "R": 1})
                self.cast_for(game, "A", source)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                pending = self.resolve(game)
                if choice is None:
                    self.assertIsNone(pending)
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    game = self.replay(game, load=True)
                    response = {"action_id": "choose", "choice": choice}
                    context = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    self.assertEqual(first.ref, context["card"])
                    option, = context["cast_options"]
                    if choice == "cast":
                        response["cast"] = {"cost_option": option["id"]}
                    result = game.act("pilot:A", response)
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if choice == "cast" else "hand",
                                 game.state.cards[first.object_id].zone)
                self.assertEqual("library", game.state.cards[later.object_id].zone)
                self.assertEqual(later.object_id, game.state.players["A"].zones["library"][-1])
                self.assertTrue(all(game.state.cards[land.object_id].zone == "exile" for land in lands))
                self.replay(game, load=True)
