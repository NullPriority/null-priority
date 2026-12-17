"""Conversion eligibility at the physical face commit boundary."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
import test_activated_self_transform as transform
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from quorune.permanent_transform import commit_transform_batch
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.transform_timestamp_model import TRANSFORM_EVENT
from scripts.build_test_database import build_fixture_database


class ConversionEligibilityTests(unittest.TestCase):
    session = transform.ActivatedTransformRuntimeTests.session
    add = transform.ActivatedTransformRuntimeTests.add
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        path = Path(directory.name) / "conversion.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json",
                "activated-self-transform-cards.json",
                "bounded-hand-cast-cards.json",
            )
        ], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Conversion", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)
        ], [commander])

    def setUp(self):
        self.engine = self.session(120028).engine
        self.assertEqual(1, self.engine.state.modal_dfc_transform_version)

    def convert(self, card, triggers):
        return commit_transform_batch(
            self.engine, (card,), reason="conversion eligibility", conversion=True,
            day_night_instruction=False, trigger_batch=triggers,
            expected_transform_counts={card.object_id: card.transform_count},
        )

    def assert_rejected(self, card):
        self.assertEqual("battlefield", card.zone)
        state = self.engine.state
        before = authoritative_state_hash(state)
        event_count = len(state.events)
        triggers = []
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as dispatch:
            self.assertEqual((), self.convert(card, triggers))
            dispatch.assert_not_called()
        self.assertEqual([], triggers)
        self.assertEqual(event_count, len(state.events))
        self.assertEqual(before, authoritative_state_hash(state))

    def test_single_faced_card(self):
        card = self.add(self.engine, "Ashnod's Altar")
        self.assertFalse(card.is_token)
        self.assertEqual("normal", self.engine.card_record(card).layout)
        self.assert_rejected(card)

    def test_single_faced_token(self):
        self.engine.create_token("A", name="Treasure Token",
                                 characteristics=TREASURE_TOKEN_CHARACTERISTICS)
        token, = (card for card in self.engine.state.cards.values() if card.is_token)
        self.assertEqual("token", token.object_kind)
        self.assert_rejected(token)

    def test_modal_spell_destinations(self):
        for name, destination in (
            ("Bala Ged Recovery // Bala Ged Sanctuary", "Sorcery"),
            ("Jwari Disruption // Jwari Ruins", "Instant"),
        ):
            with self.subTest(destination=destination):
                card = self.add(self.engine, name)
                record = self.engine.card_record(card)
                self.assertEqual("modal_dfc", record.layout)
                front, back = record.faces
                self.assertEqual((destination, "Land"), (front["type_line"], back["type_line"]))
                card.active_face = back["name"]
                self.assert_rejected(card)

    def test_modal_permanent_destination(self):
        card = self.add(self.engine, "Monica Rambeau // Photon, Living Light")
        self.assertEqual("modal_dfc", self.engine.card_record(card).layout)
        self.assertEqual("Monica Rambeau", card.active_face)
        identity, timestamp = card.logical_object_id, card.zone_timestamp
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as dispatch:
            result, = self.convert(card, [])
            dispatch.assert_called_once()
            event, payload = dispatch.call_args.args
            self.assertEqual(TRANSFORM_EVENT, event)
            self.assertIs(True, payload["conversion"])
        self.assertEqual(identity, result.logical_object_id)
        self.assertEqual(identity, card.logical_object_id)
        self.assertEqual(("Photon, Living Light", 1), (card.active_face, card.transform_count))
        self.assertGreater(card.zone_timestamp, timestamp)

    def test_conversion_preserves_active_copy_and_rejects_stale_count(self):
        from quorune.entry_copy import COPIABLE_FACE_FIELD, COPIABLE_ORACLE_FIELD
        from quorune.permanent_transform import transform_permanent

        card = self.add(self.engine, "Monica Rambeau // Photon, Living Light")
        donor = self.add(self.engine, "Ashnod's Altar")
        values = self.engine._copyable_characteristics(donor)
        values.update({COPIABLE_ORACLE_FIELD: donor.oracle_id, COPIABLE_FACE_FIELD: "front"})
        card.annotations["copy_overrides"] = dict(values)
        original = card.logical_object_id
        result, = self.convert(card, [])
        self.assertEqual(original, result.logical_object_id)
        self.assertEqual("Photon, Living Light", card.active_face)
        self.assertEqual("Ashnod's Altar", self.engine.display_name(card.object_id))
        self.assertEqual(values, card.annotations["copy_overrides"])
        before = authoritative_state_hash(self.engine.state)
        self.assertIsNone(transform_permanent(self.engine, card, expected_transform_count=0,
                                             day_night_instruction=False))
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        del card.annotations["copy_overrides"]
        self.assertEqual("Photon, Living Light", self.engine.display_name(card.object_id))
        self.assertEqual(original, card.logical_object_id)


if __name__ == "__main__":
    unittest.main()
