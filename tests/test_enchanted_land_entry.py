from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.attachments import attach_to_player
from scripts.build_test_database import build_fixture_database


class EnchantedLandEntryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "enchanted-land-entry.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/enchanted-land-entry-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Enchanted land entry", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_land_controller_is_bound_to_the_attached_player(self):
        record = self.db.lookup("Curse of the Restless Dead", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == "land.enter")
        self.assertEqual({"field": "source_attached_player", "op": "eq", "value": "$context.controller"},
                         node.event_condition)
        self.assertIn("attachment.reference.current_or_lki", node.capability_dependencies)
        self.assertIn("combat.trigger.decayed", node.capability_dependencies)
        for before, after in (("enchanted player controls", "enchanted player owns"),
                              ("a land", "a basic land"), ("decayed", "an unknown ability")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_land_play_creates_one_decayed_zombie_for_the_curse_controller(self):
        for enchanted in ("A", "C"):
            with self.subTest(enchanted=enchanted):
                game = self.session(519301 + int(enchanted == "A"))
                source = self.add(game.engine, "Curse of the Restless Dead", seat="B")
                land = self.add(game.engine, "Forest", zone="hand")
                creature = self.add(game.engine, "Grizzly Bears", zone="hand")
                self.assert_closed(game, source)
                attach_to_player(game.state.cards, game.state.players, source, enchanted,
                                 source_timestamp=game.engine._next_zone_timestamp())
                self.prepare(game, mana={"G": 2})
                self.checkpoint(game)
                self.cast(game, "A", creature)
                self.resolve_top(game)
                self.assertFalse(game.state.stack)
                result = game.act("pilot:A", {"action_id": "play-land:" + land.ref})
                self.assertTrue(result.ok, result.summary)
                expected = int(enchanted == "A")
                self.assertEqual(expected, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(expected, len(tokens))
                if expected:
                    token, = tokens
                    self.assertEqual("B", token.controller)
                    data = game.engine._effective_card_data(token)
                    self.assertEqual(("Zombie Token", "2", "2"), (data["name"], data["power"], data["toughness"]))
                    self.assertIn("decayed", game.engine._combat_keywords(token))
                self.replay(game, load=True)
