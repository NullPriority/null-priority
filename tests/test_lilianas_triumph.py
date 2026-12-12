"""Liliana's Triumph settles sacrifice before checking the resolving controller's planeswalker."""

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


CARD = "Liliana's Triumph"
COMMANDER = "Generic Bound Commander"


class LilianasTriumphTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "lilianas-triumph.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "lilianas-triumph-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Liliana's Triumph",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _pick(self, game, seat, card):
        self.assertEqual([seat], game.state.pending_decision.actors)
        command = {"action_id": "choose", "cards": [card.ref]}
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def test_ordinary_sacrifice_precedes_only_controlled_liliana_private_discards(self):
        for ours in (False, True):
            with self.subTest(controller_has_liliana=ours):
                game = self.session(9223775 + int(ours))
                game.state.config.semantic_policy = "trusted_only"
                spell = self.add(game.engine, CARD, zone="hand", ref="triumph-spell")
                liliana = self.add(game.engine, "Trial Liliana Walker", seat="A" if ours else "B",
                                   ref="triumph-liliana")
                jace = self.add(game.engine, "Jace Beleren", ref="triumph-jace")
                for walker in (liliana, jace):
                    walker.counters["loyalty"] = 3
                    walker.annotations["loyalty_initialized"] = True
                creatures = {
                    seat: self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"triumph-creature-{seat}")
                    for seat in "ABCD"
                }
                cards = {
                    seat: self.add(game.engine, "Generic Bound Body", seat=seat, zone="hand",
                                   ref=f"triumph-private-{seat}")
                    for seat in "ABCD"
                }
                self.assert_closed(game, spell)
                self.prepare(game, mana={"B": 1, "C": 1})
                self.checkpoint(game)
                self.cast(game, "A", spell)
                pending = self.resolve(game)
                self.assertEqual(("choice.apnap", ["B"]), (pending.kind, pending.actors))
                for seat in "BCD":
                    self._pick(game, seat, creatures[seat])
                self.assertEqual("battlefield", game.state.cards[creatures["A"].object_id].zone)
                for seat in "BCD":
                    self.assertEqual("graveyard", game.state.cards[creatures[seat].object_id].zone)
                    self.assertEqual("hand", game.state.cards[cards[seat].object_id].zone)

                if ours:
                    pending = self.resolve(game)
                    self.assertEqual(["B"], pending.actors)
                    self.assertNotIn(cards["B"].ref, json.dumps(game.packet("pilot:C", full=True)))
                    game = self.replay(game, load=True)
                    for seat in "BCD":
                        forbidden = {"action_id": "choose", "cards": [cards[seat].ref]}
                        before = authoritative_state_hash(game.state)
                        self.assertFalse(game.act("pilot:A", forbidden).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                        self._pick(game, seat, cards[seat])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[cards["A"].object_id].zone)
                for seat in "BCD":
                    expected = "graveyard" if ours else "hand"
                    self.assertEqual(expected, game.state.cards[cards[seat].object_id].zone)
                self.replay(game, load=True)

    def test_original_requires_native_planeswalker_subtype_and_ordered_result(self):
        card = self.db.lookup(CARD, fuzzy=False)

        def compile_original():
            return compile_oracle_card(
                card, capability_registry=self.registry, capability_profile="commander_review",
            )

        exact = compile_original()
        self.assertEqual("exact", exact.status, exact.material_residuals)
        prefix, conditional = exact.faces[0].nodes[0].effects
        self.assertEqual("choose_cards_apnap", prefix["op"])
        self.assertEqual("apply_if_public_condition", conditional["op"])
        query = conditional["condition"]["quantity"]["query"]
        self.assertEqual(["planeswalker"], query["types_all"])
        self.assertEqual(["liliana"], query["subtypes_all"])
        with patch("_quorune_rules_native.native_sacrifice_then_planeswalker_discard_subtype", return_value=None):
            self.assertTrue(compile_original().material_residuals)
