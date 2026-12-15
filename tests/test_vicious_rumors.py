"""Vicious Rumors resolves its damage, private discards, mills, and life gain in order."""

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


CARD = "Vicious Rumors"
COMMANDER = "Generic Bound Commander"


class ViciousRumorsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "vicious-rumors.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "vicious-rumors-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Vicious Rumors",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_original_orders_damage_private_discard_mill_and_life_gain(self):
        game = self.session(9223772)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, CARD, zone="hand", ref="rumors-source")
        self.assert_closed(game, spell)
        hands = {
            seat: self.add(game.engine, "Generic Bound Body", seat=seat, zone="hand", ref=f"rumors-hand-{seat}")
            for seat in "ABCD"
        }
        libraries = {}
        for seat in "ABCD":
            top = self.add(game.engine, "Generic Bound Body", seat=seat, zone="library", ref=f"rumors-top-{seat}")
            library = game.state.players[seat].zones["library"]
            library.remove(top.object_id)
            library.append(top.object_id)
            libraries[seat] = top
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        decision = self.resolve(game)
        self.assertEqual([40, 39, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual(["B"], decision.actors)
        self.assertNotIn(hands["B"].ref, json.dumps(game.packet("pilot:C", full=True)))
        game = self.replay(game, load=True)

        for seat in "BCD":
            self.assertEqual([seat], game.state.pending_decision.actors)
            self.assertEqual(40, game.state.players["A"].life)
            self.assertTrue(all(game.state.cards[row.object_id].zone == "library" for row in libraries.values()))
            choose = {"action_id": "choose", "cards": [hands[seat].ref]}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", choose).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act(f"pilot:{seat}", choose)
            self.assertTrue(result.ok, result.summary)

        self.assertIsNone(self.resolve(game))
        self.assertEqual([41, 39, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        for seat in "BCD":
            self.assertEqual("graveyard", game.state.cards[hands[seat].object_id].zone)
            self.assertEqual("graveyard", game.state.cards[libraries[seat].object_id].zone)
        self.assertEqual("hand", game.state.cards[hands["A"].object_id].zone)
        self.assertEqual("library", game.state.cards[libraries["A"].object_id].zone)
        self.replay(game, load=True)

    def test_original_requires_native_shared_opponent_clause_segmentation(self):
        card = self.db.lookup(CARD, fuzzy=False)

        def compile_original():
            return compile_oracle_card(
                card, capability_registry=self.registry, capability_profile="commander_review",
            )

        exact = compile_original()
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertEqual(
            ["damage_each_opponent", "choose_cards_apnap", "mill", "life"],
            [effect["op"] for effect in exact.faces[0].nodes[0].effects],
        )
        with patch("_quorune_rules_native.native_opponent_discard_then_mill_clauses", return_value=None):
            self.assertTrue(compile_original().material_residuals)
