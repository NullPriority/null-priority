"""One opponent graveyard target becomes a paid spell permission for one turn."""
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class EntryExileSpellTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "entry-spell.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "static-incarnation-prevention-cards.json",
            "entry-exile-spell-grant-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Entry", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_entry_exiles_only_opposing_spell_pays_colorless_and_exiles_again(self):
        game = self.session(807163)
        source = self.add(game.engine, "Dire Fleet Daredevil", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="graveyard")
        own = self.add(game.engine, "Lightning Bolt", seat="A", zone="graveyard", ref="own-bolt")
        for card in (source, bolt, own):
            self.assert_closed(game, card)
        self.prepare(game, mana={"R": 1, "C": 2})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.until(game, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "semantic.target")
        denied = game.act("pilot:A", {"action_id": "choose", "targets": [own.ref]})
        self.assertFalse(denied.ok)
        self.target(game, "A", [bolt.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[bolt.object_id].zone)
        game = self.replay(game, load=True)
        life = game.state.players["C"].life
        self.cast_for(game, "A", game.state.cards[bolt.object_id], ["C"])
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 3, game.state.players["C"].life)
        self.assertEqual("exile", game.state.cards[bolt.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
        self.replay(game, load=True)
