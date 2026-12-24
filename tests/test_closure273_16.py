"""Regression tests for shared designation validation."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from quorune.entry_designations import ResolvingNameRestriction, resolve_entry_card_name
from quorune.errors import GameRuleError
from quorune.rules.name_stickers import (
    ACCESS, Marker, MarkerKind, StickerInstruction, limited_registration,
    placement_choices, registration, resolve_sticker,
)


class DesignationTests(TestCase):
    def test_restrictions_rechecked_on_selected_face(self):
        db = Mock()
        db.lookup.return_value.faces = (
            {"name": "Merfolk Secretkeeper", "type_line": "Creature"},
            {"name": "Venture Deeper", "type_line": "Sorcery"},
        )
        name = "Venture Deeper"
        self.assertEqual(name, resolve_entry_card_name(db, name, nonland=True, required_types=("Sorcery",)))
        with self.assertRaises(ValueError):
            resolve_entry_card_name(db, name, nonland=True, required_types=("creature",))
        for words in (("sorcery", "SORCERY"), ("unknown",), ("land",)):
            with self.assertRaises(ValueError):
                resolve_entry_card_name(db, name, nonland=True, required_types=words)
            with self.assertRaises(ValueError):
                ResolvingNameRestriction.from_effect(dict(op="choose_card_name", required_types=words, nonland=True))

    def test_owner_balance_before_payment(self):
        sheet = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"
        owner = SimpleNamespace(energy=0, poison=0, stats={ACCESS: limited_registration(opened=[sheet], chosen=[sheet])},
                                counters={"ticket": 2})
        card = SimpleNamespace(object_id="c", logical_object_id="v", zone="battlefield", owner="A",
                               controller="B", phased_out=False, permanent_composition=None, annotations={})
        host = Mock()
        host.state = SimpleNamespace(players={"A": owner, "B": SimpleNamespace(energy=0, poison=0, stats={}, counters={})},
                                     cards={"c": card})
        from contextlib import nullcontext
        host.transaction.return_value = nullcontext()
        sticker = Marker(sheet, MarkerKind.ABILITY, 1)
        self.assertIsNone(resolve_sticker(host, StickerInstruction("B", "c", "v", sticker)))
        host.transaction.assert_not_called()
        self.assertNotIn(sticker, placement_choices(host.state, "A", card))
        with self.assertRaisesRegex(GameRuleError, "Insufficient tickets"):
            resolve_sticker(host, StickerInstruction("A", "c", "v", sticker))
        self.assertEqual({}, card.annotations)
        owner.counters["ticket"] = 3
        self.assertIn(sticker, placement_choices(host.state, "A", card))

    def test_reject_boolean_quantity_before_catalog_lookup(self):
        db = Mock()
        deck = SimpleNamespace(entries=[SimpleNamespace(board="stickers", quantity=True, name="sheet")])
        with self.assertRaises(GameRuleError):
            registration(db, deck, seed=1, seat="A")
        db.lookup.assert_not_called()
