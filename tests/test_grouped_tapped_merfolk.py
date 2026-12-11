from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.grouped_tapped_merfolk import CAPABILITY, EVENT
from scripts.build_test_database import build_fixture_database


class GroupedTappedMerfolkTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "grouped-tapped-merfolk.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/grouped-tapped-merfolk-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Grouped Merfolk taps", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_grouped_tap_text_is_required_for_the_original_ability(self):
        card = self.db.lookup("Deeproot Pilgrimage", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == EVENT)
                self.assertIn(CAPABILITY, node.capability_dependencies)
                with patch("quorune.native_rules.native.native_tapped_merfolk_group_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def test_real_attack_taps_one_group_and_excludes_tokens_and_opponent_sources(self):
        for index, mode in enumerate(("multiple", "single", "token_only")):
            with self.subTest(mode=mode):
                game = self.session(38200011 + index)
                source = self.add(game.engine, "Deeproot Pilgrimage")
                foreign = self.add(game.engine, "Deeproot Pilgrimage", seat="B", ref="opponent-observer")
                coral = self.add(game.engine, "Coral Merfolk", ref="coral")
                pearl = self.add(game.engine, "Merfolk of the Pearl Trident", ref="pearl")
                existing = self.add(game.engine, "Coral Merfolk", ref="existing-merfolk-token")
                existing.is_token = True
                existing.object_kind = "token"
                for card in (coral, pearl, existing):
                    card.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.assert_closed(game, foreign)
                self.prepare(game)
                self.checkpoint(game)
                attacks = [(existing, "D")]
                if mode != "token_only":
                    attacks.append((coral, "B"))
                if mode == "multiple":
                    attacks.append((pearl, "C"))
                self.attack(game, attacks)
                expected = int(mode != "token_only")
                self.assertEqual(expected, self.trigger_count(game, source))
                self.assertEqual(0, self.trigger_count(game, foreign))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values()
                          if card.is_token and card.ref != existing.ref and card.zone == "battlefield"]
                self.assertEqual(expected, len(tokens))
                if tokens:
                    token, = tokens
                    data = game.engine._effective_card_data(token)
                    self.assertEqual("A", token.controller)
                    self.assertEqual(("1", "1"), (str(data["power"]), str(data["toughness"])))
                    self.assertIn("Merfolk", data["type_line"])
                    self.assertIn("hexproof", [keyword.casefold() for keyword in data["keywords"]])
                self.replay(game, load=True)
