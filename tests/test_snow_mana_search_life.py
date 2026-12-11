import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.cast_event_amounts import CAST_LOCKED_AMOUNT_FIELD
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.snow_mana_search_life import CAPABILITY, MECHANIC, node_dependencies
from scripts.build_test_database import build_fixture_database


class SnowManaSearchLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "snow-mana-search-life.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/snow-mana-search-life-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Search and life from committed snow payment", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_original_needs_native_search_life_recognition_and_fixed_order(self):
        record = self.db.lookup("Search for Glory", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = ir.faces[0].nodes
                self.assertIn(CAPABILITY, spell.capability_dependencies)
                search, life = spell.effects
                self.assertTrue(search["reveal"])
                self.assertTrue(search["shuffle_after"])
                self.assertEqual((), node_dependencies(
                    (life, search), None, (MECHANIC,),
                ))
                self.assertEqual((), node_dependencies(
                    (search, {**life, "delta": 2}), None, (MECHANIC,),
                ))
                with patch("quorune.native_rules.native.is_committed_snow_mana_search_life_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_mixed_mana_original_and_spell_copy_use_their_own_payments(self):
        game = self.session(35540001)
        source = self.add(game.engine, "Search for Glory", zone="hand")
        for index, name in enumerate(("Snow-Covered Plains", "Snow-Covered Plains", "Plains")):
            self.add(game.engine, name, ref=f"glory-pay-{index}")
        copy = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        for index in range(2):
            self.add(game.engine, "Mountain", seat="B", ref=f"glory-copy-pay-{index}")
        snow = self.add(game.engine, "Snow-Covered Island", zone="library", ref="glory-snow-found")
        legendary = self.add(game.engine, "Isamaru, Hound of Konda", zone="library", ref="glory-legendary-found")
        saga = self.add(game.engine, "The Eldest Reborn", zone="library", ref="glory-saga-found")
        wrong = self.add(game.engine, "Frost Bite", zone="library", ref="glory-snow-nonpermanent")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        life = {seat: game.state.players[seat].life for seat in "ABCD"}
        shuffles = game.state.players["A"].stats.get("shuffle_count", 0)

        self.cast_for(game, "A", source)
        original = game.state.stack[-1]
        self.assertEqual(2, original.context[CAST_LOCKED_AMOUNT_FIELD]["amount"])
        self.cast_for(game, "B", copy, [original.ref])
        self.resolve_top(game)
        choice = self.resolve(game)
        self.assertEqual(("semantic.search", ["B"]), (choice.kind, choice.actors))
        response = {"action_id": "choose", "search_cards": []}
        result = game.act("pilot:B", response)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(life["B"], game.state.players["B"].life)

        choice = self.resolve(game)
        self.assertEqual(("semantic.search", ["A"]), (choice.kind, choice.actors))
        legal = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertTrue({snow.ref, legendary.ref, saga.ref} <= set(legal))
        self.assertNotIn(wrong.ref, legal)
        self.assertNotIn(saga.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertEqual(life["A"], game.state.players["A"].life)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [saga.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life["A"] + 2, game.state.players["A"].life)
        self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
        self.assertEqual("hand", game.state.cards[saga.object_id].zone)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in (snow, legendary, wrong)))
        self.replay(game, load=True)
