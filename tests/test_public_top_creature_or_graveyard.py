"""Nylea publicly reveals one card and presents a graveyard choice only for a noncreature."""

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
from quorune.rules.library_selection_capability_shapes import REVEALED_TOP_CREATURE_OR_GRAVEYARD_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Nylea, Keen-Eyed"


class PublicTopCreatureOrGraveyardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "public-top-creature-or-graveyard.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/public-top-creature-or-graveyard-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Public top destination", [DeckEntry(commander, 1, "commander"),
                                                             DeckEntry("Plains", 30)], [commander])

    def test_native_reveal_branch_closes_under_each_supported_profile(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                activation, = [node for node in ir.faces[0].nodes if node.event == "activate"]
                self.assertIn(REVEALED_TOP_CREATURE_OR_GRAVEYARD_CAPABILITY, activation.capability_dependencies)
                with patch("quorune.native_rules.native.native_revealed_top_creature_or_graveyard_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_paid_reveal_takes_creature_and_offers_two_destinations_for_noncreature(self):
        for index, mode in enumerate(("hand", "graveyard", "keep")):
            with self.subTest(mode=mode):
                game = self.session(62948800 + index)
                source = self.add(game.engine, CARD, ref="nylea-original-source")
                decoy = self.add(game.engine, "Plains", zone="library", ref="nylea-next-card")
                revealed = self.add(game.engine, "Grizzly Bears" if mode == "hand" else "Plains",
                                    zone="library", ref="nylea-original-top")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 2, "G": 1})
                self.checkpoint(game)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
                result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                pending = self.resolve(game)
                reveal, = [event for event in game.state.events if event.code == "library.top.reveal"]
                self.assertEqual(revealed.printed_name, reveal.details["card"])
                if mode == "hand":
                    self.assertIsNone(pending)
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    command = {"action_id": "choose", "choice": mode}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                expected = "library" if mode == "keep" else mode
                self.assertEqual(expected, game.state.cards[revealed.object_id].zone)
                head = revealed if mode == "keep" else decoy
                self.assertEqual(head.object_id, game.state.players["A"].zones["library"][-1])
                self.replay(game, load=True)
