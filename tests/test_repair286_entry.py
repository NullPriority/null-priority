from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.entry_copy import (
    COPIABLE_ORACLE_FIELD, copied_entry_preview, finalized_copy_event,
    restore_prepared_copy_entry, serialize_prepared_copy_entry,
)
from quorune.model import CardInstance
from quorune.replacement.operations import SetField
from quorune.replacement_effects import ReplaceableEvent
from quorune.rules.copied_flip_faces import CopiedFlipFaces, current_flip_copy_values
from quorune.rules.linked_graveyard_entry import LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD
from quorune.semantic_runtime.entry_copy import _copy_form_view
from quorune.semantic_runtime.zone_replacement_model import PreparedZoneChange


class EntryTests(TestCase):
    def setUp(self):
        self.card = CardInstance("id", "ref", "original", "Old", "A", "B", "graveyard")
        self.values = {COPIABLE_ORACLE_FIELD: "new", "name": "New"}
        self.payload = {"entry_copy": self.values, "logical_object_id": self.card.logical_object_id}

    def test_repair286_entry_EntryTests_status(self):
        self.card.annotations["flipped"] = True
        self.card.tapped = self.card.face_down = True
        self.values.update(CopiedFlipFaces(self.values, {**self.values, "name": "Other"})
                           .current_values(flipped=False))
        view = _copy_form_view(self.card, self.values)
        preview = copied_entry_preview(self.card, NS(event=NS(payload=self.payload)))
        for card in (view, preview):
            self.assertFalse(card.tapped or card.face_down or card.phased_out)
            card.zone = "battlefield"
            base = card.annotations["copy_overrides"]
            self.assertEqual("New", current_flip_copy_values(card, base)["name"])
            card.annotations["flipped"] = True
            self.assertEqual("Other", current_flip_copy_values(card, base)["name"])
            self.assertEqual("New", base["name"])
        self.payload["tapped"] = True
        self.assertTrue(copied_entry_preview(self.card, NS(event=NS(payload=self.payload))).tapped)
        self.assertTrue(self.card.face_down and self.card.annotations["flipped"])

    def test_repair286_entry_EntryTests_links(self):
        key = LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD
        self.card.annotations[key] = {"form": "prior"}
        self.assertNotIn(key, _copy_form_view(self.card, self.values).annotations)
        with self.assertRaises(ValueError):
            _copy_form_view(self.card, {**self.values, key: self.card.annotations[key]})
        self.assertEqual("prior", self.card.annotations[key]["form"])

    def test_repair286_entry_EntryTests_replay(self):
        counter = ReplaceableEvent("child", "counter.place", "C", {"amount": 2})
        event = ReplaceableEvent("move", "zone.change", "B", self.payload, children=(counter,))
        plan = PreparedZoneChange("id", self.card.logical_object_id, "graveyard", "battlefield",
                                  "B", "front", 1, 1, "battlefield", event=event, counter_events=(counter,))
        wire = serialize_prepared_copy_entry(plan)
        for _ in range(2):
            restored = restore_prepared_copy_entry(wire, revision=2)
            self.assertEqual((counter,), restored.counter_events)
            self.assertEqual("New", copied_entry_preview(self.card, restored).annotations["copy_overrides"]["name"])
        for key, value in (("counter_events", []), ("entry_tapped", True), ("logical_object_id", "id@1")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                restore_prepared_copy_entry({**wire, key: value}, revision=2)
        self.card.zone_change_counter += 1
        with self.assertRaises(ValueError):
            copied_entry_preview(self.card, NS(event=event))

    def test_donor(self):
        effect = NS(effect_id="copy", occurrence_id="first", operations=(
            SetField("entry_copy", self.values), SetField("entry_copy_source", "donor")))
        rows = [NS(event_id="e", path=(), effect_id=k) for k in ("copy", "decline:next")]
        event = NS(event_id="e", payload={**self.payload, "entry_copy_source": "donor"})
        self.assertIs(event, finalized_copy_event(event, [effect], rows))
        event.payload["entry_copy_source"] = "other"
        with self.assertRaises(ValueError):
            finalized_copy_event(event, [effect], rows)
