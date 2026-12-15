import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_search_model import DISTINCT_QUALIFIED_SEARCH_CAPABILITY, FixedCountedLibrarySearchTemplate
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DistinctTownSearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "distinct-town-search.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/distinct-town-search-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Distinct basic land or Town search", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_search_requires_its_basic_or_town_set_and_tapped_result(self):
        record = self.db.lookup("Reach the Horizon", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = ir.faces[0].nodes
                self.assertIn(DISTINCT_QUALIFIED_SEARCH_CAPABILITY, spell.capability_dependencies)
                effect, = spell.effects
                self.assertTrue(FixedCountedLibrarySearchTemplate.from_effect(effect).is_distinct_basic_or_town_search)
                for change in ({"enters_tapped_override": False}, {"reveal": True},
                               {"selector": {"types": ["land"]}}, {"count": {"minimum": 0, "maximum": 3}}):
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        FixedCountedLibrarySearchTemplate.from_effect({**effect, **change})
                with patch("quorune.native_rules.native.native_distinct_basic_or_town_search", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_distinct_basic_land_and_town_enter_tapped_and_shuffle(self):
        for find in (True, False):
            with self.subTest(find=find):
                game = self.session(34830011 + int(find))
                source = self.add(game.engine, "Reach the Horizon", zone="hand")
                basics = tuple(self.add(game.engine, "Plains", zone="library", ref=f"reach-basic-{i}") for i in range(2))
                town = self.add(game.engine, "Adventurer's Inn", zone="library", ref="reach-town")
                wrong = self.add(game.engine, "Evolving Wilds", zone="library", ref="reach-nonbasic-nontown")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 3, "G": 1})
                self.checkpoint(game)
                shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
                life = game.state.players["A"].life

                self.cast(game, "A", source)
                self.assertEqual("semantic.search", self.resolve(game).kind)
                schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                self.assertEqual((0, 2), (schema["minimum"], schema["maximum"]))
                self.assertTrue({card.ref for card in (*basics, town)} <= set(schema["legal_refs"]))
                self.assertNotIn(wrong.ref, schema["legal_refs"])
                observer = json.dumps(game.packet("pilot:B", full=True))
                self.assertNotIn(town.ref, observer)
                before = authoritative_state_hash(game.state)
                for seat, chosen in (("A", basics), ("A", [wrong]), ("B", [town])):
                    result = game.act(f"pilot:{seat}", {"action_id": "choose", "search_cards": [c.ref for c in chosen]})
                    self.assertFalse(result.ok, result.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))

                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose",
                                              "search_cards": [basics[1].ref, town.ref] if find else []})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
                for card in (basics[1], town):
                    current = game.state.cards[card.object_id]
                    self.assertEqual("battlefield" if find else "library", current.zone)
                    if find:
                        self.assertTrue(current.tapped)
                self.assertEqual(life + (2 if find else 0), game.state.players["A"].life)
                self.assertTrue(all(game.state.cards[c.object_id].zone == "library" for c in (basics[0], wrong)))
                self.replay(game, load=True)
