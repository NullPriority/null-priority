from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.discover_model import SHUFFLED_NONLAND_REVEAL_CAPABILITY, SHUFFLED_NONLAND_REVEAL_VERSION
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ShuffledNonlandRevealTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "shuffled-nonland-reveal.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/shuffled-nonland-reveal-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Shuffled nonland reveal", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def choose(self, game, seat, **choices):
        command = {"action_id": "choose", **choices}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def test_native_shuffle_reveal_template_keeps_the_full_original_and_demonstrate(self):
        record = self.db.lookup("Creative Technique", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = (node for node in ir.faces[0].nodes if node.event == "resolve")
                self.assertIn(SHUFFLED_NONLAND_REVEAL_CAPABILITY, spell.capability_dependencies)
                self.assertEqual(SHUFFLED_NONLAND_REVEAL_VERSION, spell.effects[0]["schema_version"])
                self.assertTrue(any(node.event == "spell.cast" for node in ir.faces[0].nodes))
                with patch("quorune.native_rules.native.is_shuffled_nonland_reveal_cast_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_demonstrate_copies_shuffle_their_own_libraries_then_cast_or_leave_exiled(self):
        game = self.session(38500011)
        source = self.add(game.engine, "Creative Technique", zone="hand")
        own = self.add(game.engine, "Generic Bound Body", zone="library", ref="creative-own-body")
        foreign = self.add(game.engine, "Generic Bound Body", seat="B", zone="library", ref="creative-foreign-body")
        own.known_to = own.revealed_to = []
        foreign.known_to = foreign.revealed_to = []
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "R": 1})
        self.checkpoint(game)

        self.cast(game, "A", source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose(game, "A", choice="copy")
        self.choose(game, "A", choice="B")
        self.assertEqual([("A", "spell"), ("A", "spell_copy"), ("B", "spell_copy")],
                         [(item.controller, item.kind) for item in game.state.stack])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("exile", game.state.cards[foreign.object_id].zone)
        self.assertEqual("library", game.state.cards[own.object_id].zone)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["cast_options"]
        option, = options
        game = self.replay(game, load=True)
        self.choose(game, "B", choice="cast", cast={"cost_option": option["id"]})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
        self.assertEqual("B", game.state.cards[foreign.object_id].controller)
        self.assertEqual("exile", game.state.cards[own.object_id].zone)
        self.choose(game, "A", choice="decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[own.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(any(card.zone == "exile" and card.printed_name == "Generic Bound Plains"
                             for card in game.state.cards.values()))
        self.replay(game, load=True)
