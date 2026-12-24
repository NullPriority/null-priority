"""Frozen registration and declaration validation under CR 903.4."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.deck import CommanderDeckConstraints, CommanderDeckInventory
from quorune.designated_construction import IdentitySnapshot, registered_identity
from quorune.model import CardInstance
from quorune.rules.activation import commander_identity_life as price
from unittest.mock import patch
from quorune.carddb import CardRecord
from quorune.deck import DeckDefinition, DeckEntry


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.record = CardRecord(
            oracle_id="leader", name="Leader", mana_cost="", mana_value=0,
            type_line="Legendary Creature - Wizard", oracle_text="", power="1",
            toughness="1", loyalty=None, defense=None, colors=(), color_identity=(),
            keywords=(), produced_mana=(), layout="normal", released_at="2020-01-01",
            legalities={"commander": "legal"}, faces=(), raw={},
        )
        self.deck = DeckDefinition("Deck", [DeckEntry("Leader", board="commander")], ["Leader"])
        self.state = SimpleNamespace(cards={}, commander_oracle_ids={"A": ["leader"]})

    def physical(self, record):
        card = CardInstance("id", "A01", record.oracle_id, record.name, "A", "A", "command",
                            is_commander=True, initial_identity=IdentitySnapshot.capture(record))
        self.state.cards["id"] = card
        return card

    def test_frozen(self):
        card = self.physical(replace(self.record, mana_cost="{U}"))
        card.zone = "battlefield"
        card.controller = "B"
        card.zone_change_counter += 1
        wire = card.to_dict()
        self.assertEqual(wire, card.to_dict(copy_payload=False))
        self.state.cards["id"] = CardInstance.from_dict(wire)
        self.assertEqual(registered_identity(self.state, None, "A"), {"U"})
        with self.assertRaises(ValueError):
            CardInstance.from_dict(dict(wire, oracle_id="substitution"))
        wire.pop("initial_identity")
        self.state.cards["id"] = CardInstance.from_dict(wire)
        self.assertNotIn("initial_identity", self.state.cards["id"].to_dict())
        db = SimpleNamespace(by_oracle_id=lambda key: self.record)
        self.assertEqual(registered_identity(self.state, db, "A"), set())

    def test_physical_registration(self):
        from quorune.composition_snapshot import CompositionObjectSnapshot
        from quorune.composition_storage import PermanentCompositionStorage
        from quorune.permanent_composition import MergePosition

        root = CardInstance("base", "A02", "base", "Base", "A", "B", "battlefield")
        leader = self.physical(replace(self.record, mana_cost="{U}"))
        leader.zone = "stack"
        leader.commander_designation_id = "commander:A:1"
        capture = CompositionObjectSnapshot.capture
        storage = PermanentCompositionStorage.single(capture(root, copiable_values={}, controller="B"))
        incoming = capture(leader, copiable_values={}, controller="A", stack_ref="s1", stack_kind="spell")
        root.permanent_composition = storage.merge(
            incoming, position=MergePosition.TOP, timestamp=1, expected_object=storage.topology.object_identity
        )
        root.is_commander = True
        carrier = CardInstance.from_dict(root.to_dict())
        self.state.cards = {"base": carrier}
        self.assertEqual(registered_identity(self.state, None, "A"), {"U"})
        other = CardInstance("other", "B01", "second", "Second", "B", "B", "library",
                             is_commander=True, initial_identity=IdentitySnapshot("second", ()))
        self.state.cards["other"] = other
        self.state.commander_oracle_ids["B"] = ["second"]
        self.assertEqual(registered_identity(self.state, None, "B"), frozenset())
        self.assertIsNone(registered_identity(self.state, None, "C"))
        carrier.zone_change_counter += 1
        with self.assertRaises(ValueError):
            registered_identity(self.state, None, "A")
        self.assertEqual(registered_identity(self.state, None, "B"), frozenset())

    def test_partial_snapshot(self):
        leader = self.physical(self.record)
        leader.zone = "hand"
        self.state.cards["base"] = CardInstance(
            "base", "A02", "base", "Base", "A", "A", "library",
            initial_identity=IdentitySnapshot("base", ()),
        )
        leader.initial_identity = None
        db = SimpleNamespace(by_oracle_id=lambda key: self.record)
        with self.assertRaises(ValueError):
            registered_identity(self.state, db, "A")
        del self.state.cards["base"]
        wire = leader.to_dict()
        self.assertNotIn("initial_identity", wire)
        self.state.cards["id"] = CardInstance.from_dict(wire)
        self.assertEqual(registered_identity(self.state, db, "A"), frozenset())

    def test_versioned_snapshot_loss(self):
        self.state.registered_identity_version = 1
        self.physical(self.record).initial_identity = None
        db = SimpleNamespace(by_oracle_id=lambda key: self.fail("live lookup"))
        with self.assertRaises(ValueError):
            registered_identity(self.state, db, "A")
        self.state.cards.clear()
        with self.assertRaises(ValueError):
            registered_identity(self.state, db, "A")
        self.state.registered_identity_version = True
        with self.assertRaisesRegex(ValueError, "version"):
            registered_identity(self.state, db, "A")

    def test_legacy_registration_lookup(self):
        self.state.registered_identity_version = None
        self.physical(self.record).initial_identity = None
        db = SimpleNamespace(by_oracle_id=lambda key: replace(self.record, mana_cost="{R}"))
        self.assertEqual(registered_identity(self.state, db, "A"), {"R"})

    def test_declaration(self):
        record = replace(self.record, oracle_text="If Leader is your commander, choose a color before the game begins.")
        preview = CommanderDeckConstraints.preview_declared_color
        constraints, binding = preview(record, "A:1", "U")
        self.assertTrue(constraints.permits_identity(replace(self.record, mana_cost="{U}")))
        self.assertFalse(constraints.permits_identity(replace(self.record, mana_cost="{R}")))
        self.assertEqual(binding.reveal("A:1", "U"), "U")
        for designation, color in (("A:2", "U"), ("A:1", "R")):
            with self.assertRaises(ValueError):
                binding.reveal(designation, color)
        for color in ("C", "", "UR", None):
            with self.assertRaises(ValueError):
                preview(record, "A:1", color)
        with self.assertRaises(ValueError):
            preview(self.record, "A:1", "U")
        self.deck.metadata["commander_color"] = "U"
        inventory = CommanderDeckInventory.resolve(SimpleNamespace(lookup=lambda name: record), self.deck)
        with self.assertRaisesRegex(ValueError, "unsupported pregame"):
            inventory.commanders(required=True)
        with self.assertRaises(ValueError):
            IdentitySnapshot.from_dict(dict(IdentitySnapshot.capture(record).to_dict(), chosen="U"))

    def test_malformed_registration_is_not_absence(self):
        for ids in (None, False, 0, "", {}, set(), [" "], [False]):
            self.state.commander_oracle_ids["A"] = ids
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                registered_identity(self.state, None, "A")

    def test_absence_requires_consistent_physical_registration(self):
        self.physical(self.record)
        for version in (None, 1):
            self.state.registered_identity_version = version
            for registrations in ({}, {"A": []}, {"A": ()}):
                self.state.commander_oracle_ids = registrations
                with self.subTest(version=version, registrations=registrations), self.assertRaises(ValueError):
                    registered_identity(self.state, None, "A")
                self.assertIsNone(registered_identity(self.state, None, "B"))
        self.state.cards.clear()
        self.assertIsNone(registered_identity(self.state, None, "A"))
        self.state.registered_identity_version = False
        with self.assertRaisesRegex(ValueError, "version"):
            registered_identity(self.state, None, "A")

    def test_price(self):
        self.physical(self.record)
        program = SimpleNamespace(capability_dependencies=(price.ACTIVATION_COMMANDER_LIFE_CAPABILITY,))
        host = SimpleNamespace(state=self.state, card_db=None, semantics={"key": program},
                               semantic_program_is_current_trusted=lambda value: True)
        ability = SimpleNamespace(builtin_semantic_key="key")
        with patch.object(price, "uses_commander_identity_life", return_value=True), patch.object(
            price, "commander_identity_life_draw_runtime_dependencies", return_value=True
        ):
            self.assertEqual(price.current_commander_identity_life(host, "A", ability), 0)
            self.state.commander_oracle_ids["A"] = []
            leader = self.state.cards["id"]
            leader.is_commander = False
            self.assertIsNone(registered_identity(self.state, None, "A"))
            self.assertIsNone(price.current_commander_identity_life(host, "A", ability))
            leader.is_commander = True
            self.state.commander_oracle_ids["A"] = ["other"]
            self.assertIsNone(price.current_commander_identity_life(host, "A", ability))
