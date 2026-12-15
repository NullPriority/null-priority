"""CR 106.6, 116.2, 702.6. Check actual payment, including the post-load path."""

from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.activation_mana_restriction_text import _mana_spend_restriction
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_restrictions import (
    ability_mana_spend_context, mana_restriction_allows, spell_mana_spend_context,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SpecialRestrictedManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "restricted.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/special-restricted-mana-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Restricted", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def play(self, game, action, **fields):
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": action, **fields})
        self.assertTrue(result.ok, result.summary)

    def produce(self, game, source, **fields):
        card = game.state.cards[source.object_id]
        ability, = [a for a in game.engine._activated_abilities(card) if a.mana_spend_restriction]
        self.play(game, f"activate:{card.ref}:{ability.ability_id}", **fields)
        self.assertTrue(game.state.cards[card.object_id].tapped)

    def test_reject_wrong_action_or_incomplete_restriction(self):
        for tail in ("turn permanents face down", "activate an equip ability",
                     "turn permanents face up or cast them", "turn permanents face up. Draw a card."):
            self.assertIsNone(_mana_spend_restriction("Add {R}. Spend this mana only to " + tail))
        equipment = "Artifact — Equipment"
        self.assertFalse(mana_restriction_allows("equipment_spell_or_equip",
                                                ability_mana_spend_context(equipment)))
        self.assertFalse(mana_restriction_allows("equipment_spell_or_equip",
                                                spell_mana_spend_context("Artifact")))
        self.assertTrue(mana_restriction_allows("equipment_spell_or_equip",
                                               spell_mana_spend_context(equipment)))
        self.assertFalse(mana_restriction_allows("turn_face_up_only", "mana-turn-face-up-v1;extra"))

    def test_face_up_payment_survives_load_and_cannot_cast(self):
        game = self.session(106611)
        zealot = self.add(game.engine, "Overgrown Zealot")
        zealot.acquired_control_turn_count = -1
        morph = self.add(game.engine, "Lumithread Field", zone="hand")
        spell = self.add(game.engine, "Generic Bound Body", zone="hand")
        self.assert_closed(game, zealot)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.play(game, "cast-morph:" + morph.ref)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[morph.object_id].face_down)
        self.produce(game, zealot, mana_output={"W": 2})
        game = self.replay(game, load=True)
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, "turn-face-up:" + morph.ref)
        self.assertFalse(game.state.cards[morph.object_id].face_down)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("W", 0))
        self.replay(game, load=True)

    def test_equipment_spell_and_equip_both_accept_restricted_mana(self):
        for cast in (True, False):
            with self.subTest(cast=cast):
                game = self.session(106612 + int(cast))
                source = self.add(game.engine, "Freya Crescent")
                source.acquired_control_turn_count = -1
                weapon = self.add(game.engine, "Bonesplitter", zone="hand" if cast else "battlefield")
                self.assert_closed(game, source)
                self.prepare(game, mana={})
                self.checkpoint(game)
                self.produce(game, source)
                game = self.replay(game, load=True)
                if cast:
                    self.play(game, "cast:" + weapon.ref, pay="auto")
                else:
                    self.priority(game, "A")
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    equip, = [a for a in actions if a["id"].startswith(f"activate:{weapon.ref}:")]
                    self.play(game, equip["id"], targets=[source.ref], pay="auto")
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[weapon.object_id]
                self.assertEqual("battlefield", card.zone)
                if not cast:
                    self.assertEqual(source.object_id, card.attached_to)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("R", 0))
                self.replay(game, load=True)
