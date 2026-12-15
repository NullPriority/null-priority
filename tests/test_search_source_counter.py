"""Mandatory private search, shuffle, then type-dependent source counter."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_dragon_graveyard_search_copy as searches
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SearchSourceCounterTests(InheritedNativeFixture, unittest.TestCase):
    activate = searches.DragonGraveyardSearchCopyTests.activate
    search = searches.DragonGraveyardSearchCopyTests.search
    choose = searches.DragonGraveyardSearchCopyTests.choose
    put_on_top = searches.DragonGraveyardSearchCopyTests.put_on_top
    reject_choice = searches.DragonGraveyardSearchCopyTests.reject_choice

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "search.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / filename for filename in (
            "bound-effect-program-cards.json", "search-source-counter-cards.json",
            "ability-label-composition-cards.json", "targeted-library-exile-cards.json",
        )], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Search", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_private_graveyard_search_checks_card_type_after_shuffle(self):
        for index, name in enumerate(("Unsummon", "Generic Bound Plains")):
            with self.subTest(card=name):
                game = self.session(635120 + index)
                source = self.add(game.engine, "Oriq Loremage")
                self.assert_closed(game, source)
                card = self.put_on_top(game, name, "private-search-result")
                self.prepare(game)
                self.checkpoint(game)
                ctx = self.search(game, source)
                self.assertIn(card.ref, [row["id"] for row in ctx["search_cards"]])
                self.assertNotIn(card.ref, json.dumps(game.packet("spectator", full=True)))
                self.reject_choice(game, "B", [card.ref])
                self.reject_choice(game, "A", [])
                game = self.replay(game, load=True)
                self.choose(game, card.ref)
                self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.assertEqual(1 - index, game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)
