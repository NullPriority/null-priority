import unittest

from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.graveyard_self_return import graveyard_self_return_result
from quorune.manifest import face_down_entry_source_zone


HEAD = "Whenever a permanent you control is turned face up, "
BODY = "you may return this card from your graveyard to the battlefield face up or face down."


def bind(text):
    return fixed_counter_trigger_binding(text, card_name="Deathmist Raptor")


class FaceUpGraveyardReturnTests(unittest.TestCase):
    def test_face_up_graveyard_source(self):
        binding = bind(HEAD + BODY)
        self.assertEqual(binding.active_zone, "graveyard")
        self.assertEqual(binding.event.value, "permanent.turned_face_up")
        self.assertEqual(binding.event_condition, {
            "field": "controller", "op": "eq", "value": "$source.owner",
        })
        self.assertEqual(binding.body, BODY)

    def test_face_up_other_card_stays_battlefield(self):
        binding = bind(HEAD + BODY.replace("this card", "a creature card"))
        self.assertTrue(binding is None or binding.active_zone == "battlefield")

    def test_return_cannot_use_manifest_or_cloak(self):
        for cloaked in (True, False):
            self.assertFalse(face_down_entry_source_zone("graveyard", cloaked=cloaked))

    def test_face_up_graveyard_choice_required(self):
        binding = bind(HEAD + BODY)
        result = graveyard_self_return_result(binding, BODY.removeprefix("you may "), card_name="Deathmist Raptor")
        self.assertIsNotNone(result)


import tempfile
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_self_return import GRAVEYARD_SELF_ENTRY_CAPABILITY
from quorune.zone_object_state import mark_card_manifested
from scripts.build_test_database import build_fixture_database

OID = "a7d4f5aa-26d4-4363-aa5a-a26d6f791b82"


class FaceReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "return.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "precons-finish-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Return", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_face_up_graveyard_withdrawal(self):
        self.assert_shared_capability_required(OID, GRAVEYARD_SELF_ENTRY_CAPABILITY)

    def test_mutation(self):
        with patch("quorune.compiler.graveyard_self_return.graveyard_self_return_result", return_value=None):
            result = compile_oracle_card(self.db.by_oracle_id(OID), capability_registry=self.registry)
            self.assertNotEqual(result.status, "exact")

    def test_return_game(self):
        for choice in ("up", "down", "decline"):
            with self.subTest(choice=choice):
                game = self.session(708472)
                source = self.add(game.engine, "Deathmist Raptor", zone="graveyard", ref="return-own")
                self.add(game.engine, "Deathmist Raptor", zone="graveyard", seat="B", ref="return-other")
                body = self.add(game.engine, "Grizzly Bears", ref="return-turn")
                mark_card_manifested(body, controller="A")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 8, "G": 4})
                self.checkpoint(game)
                result = game.act("pilot:A", {"action_id": f"turn-face-up:{body.ref}:manifest", "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([source.object_id], [item.source_object_id for item in game.state.stack])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                before = authoritative_state_hash(game.state)
                for seat, value in (("B", "up"), ("A", "apply")):
                    denied = game.act(f"pilot:{seat}", {"action_id": "choose", "choice": value})
                    self.assertFalse(denied.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": "choose", "choice": choice})
                self.assertTrue(result.ok, result.summary)
                self.resolve(game)
                game = self.replay(game, load=True)
                card = game.state.cards[source.object_id]
                self.assertEqual("graveyard" if choice == "decline" else "battlefield", card.zone)
                self.assertEqual(choice == "down", card.face_down)
                self.assertNotIn("manifested_card", card.annotations)
                self.assertNotIn("cloaked_card", card.annotations)
