import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SpellMasterySearchManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "spell-mastery-search-mana.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/spell-mastery-search-mana-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Search then spell mastery", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_search_precedes_the_strict_mana_condition(self):
        record = self.db.lookup("Dark Petition", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                result = compile_oracle_card(record, **options)
                self.assertEqual("exact", result.status, result.material_residuals)
                self.assertEqual(("search", "apply_if_public_condition"),
                                 tuple(effect["op"] for node in result.faces[0].nodes for effect in node.effects))
                condition = result.faces[0].nodes[-1].effects[0]
                self.assertEqual(["instant", "sorcery"], condition["condition"]["quantity"]["query"]["types_any"])
                self.assertEqual(3, condition["effects"][0]["amount"])
                with patch("quorune.native_rules.native.is_spell_mastery_fixed_mana_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_private_search_shuffles_before_the_resolving_players_graveyard_condition(self):
        for mastery in (False, True):
            with self.subTest(mastery=mastery):
                game = self.session(31220011 + int(mastery))
                engine = game.engine
                spell = self.add(engine, "Dark Petition", zone="hand")
                pick = self.add(engine, "Grizzly Bears", zone="library", ref="petition-private-choice")
                self.add(engine, "Unsummon", zone="graveyard", ref="petition-own-instant")
                self.add(engine, "Dragon Fodder", zone="graveyard", seat="B", ref="petition-foreign-sorcery")
                self.add(engine, "Dragon Fodder" if mastery else "Grizzly Bears", zone="graveyard",
                         ref="petition-own-second-card")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 3, "B": 2})
                self.checkpoint(game)
                self.cast(game, "A", spell)
                self.until(game, lambda current: current.state.pending_decision.kind == "semantic.search")
                owner = game.packet("pilot:A", full=True)["decision"]
                self.assertIn(pick.ref, owner["legal_actions"][0]["choice_schema"]["legal_refs"])
                self.assertEqual(0, game.state.players["A"].mana_pool.get("B", 0))
                shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
                for seat in "BCD":
                    self.assertNotIn(pick.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
                before = authoritative_state_hash(game.state)
                choice = {"action_id": "choose", "search_cards": [pick.ref]}
                self.assertFalse(game.act("pilot:B", choice).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", choice)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("hand", game.state.cards[pick.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
                self.assertEqual(3 if mastery else 0, game.state.players["A"].mana_pool.get("B", 0))
                self.assertEqual(0, game.state.players["B"].mana_pool.get("B", 0))
                self.replay(game, load=True)
