from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.copy_value_types import CopySnapshot, COPIABLE_ORACLE_FIELD
from quorune.entry_copy import copied_entry_preview, finalized_copy_event
from quorune.model import CardInstance
from quorune.replacement.face_status_copy import COPY_HISTORY_FIELD, ENTRY_COPY_HISTORY_FIELD
from quorune.replacement.operations import SetField
from quorune.rules.copied_flip_faces import COPIED_FLIP_FACES
from quorune.semantic_runtime.entry_copy import _copy_form_view


class CopyTests(TestCase):
    def test_repair282_copies_CopyTests_entry(self):
        card = CardInstance("1", "R", "O", "Card", "A", "B", "exile")
        card.annotations.update(chosen_card_name="Old", linked_exile="hidden",
                                cast_marker="keep", scoped_copy_history={"old": True})
        values = {COPIABLE_ORACLE_FIELD: "new", "name": "New"}
        plan = NS(object_id=card.object_id, logical_object_id=card.logical_object_id,
                  event=NS(payload={"entry_copy": values, "object_ref": card.ref}))
        preview = copied_entry_preview(card, plan)
        self.assertEqual(preview.annotations, _copy_form_view(card, values).annotations)
        self.assertEqual(preview.annotations, {"cast_marker": "keep", "copy_overrides": values})
        self.assertIn(COPY_HISTORY_FIELD, card.annotations)
        plan.logical_object_id = "departed"
        with self.assertRaises(ValueError):
            copied_entry_preview(card, plan)

    def test_repair282_copies_CopyTests_faces(self):
        from quorune.rules.named_card_copy import GraveyardNote, LibrarySelectionObjectIdentity
        from quorune.replacement.immutable import FrozenMap

        faces = dict(schema_version=1, normal={"name": "One"}, alternative={"name": "Two"})
        values = {COPIABLE_ORACLE_FIELD: "o", COPIED_FLIP_FACES: faces, "name": "One",
                  "type_line": "Instant", "mana_cost": "{U}", "keywords": ["Flying"]}
        snapshot = CopySnapshot(values)
        note = GraveyardNote(LibrarySelectionObjectIdentity("id", "l", "r"), "o", "A", FrozenMap(values))
        for key in ("linked_exile", COPY_HISTORY_FIELD, "chosen_card_name", "zone"):
            faces["alternative"] = {"name": "Two", key: "private"}
            with self.assertRaises(ValueError):
                CopySnapshot(values)
            with self.assertRaises(ValueError):
                GraveyardNote.from_dict({**note.to_dict(), "values": values})
        again = CopySnapshot(snapshot.materialize()).materialize()
        self.assertEqual(again["colors"], ["U"])
        self.assertEqual(again["keywords"], ["Flying"])
        self.assertEqual(again[COPIED_FLIP_FACES]["alternative"], {"name": "Two"})
        self.assertEqual(GraveyardNote.from_dict(note.to_dict()), note)

    def test_repair282_copies_CopyTests_replay(self):
        op = SetField("entry_copy", {"power": 1})
        effect = NS(effect_id="copy", occurrence_id="o", operations=(op,))
        rows = [NS(event_id="e", effect_id="copy", path=())]
        event = NS(event_id="e", payload={"entry_copy": {"power": 1}})
        self.assertIs(finalized_copy_event(event, [effect], rows), event)
        for payload in ({"entry_copy": {"power": True}},
                        {"entry_copy": {"power": 1}, ENTRY_COPY_HISTORY_FIELD: {"old": True}}):
            event.payload = payload
            with self.assertRaises(ValueError):
                finalized_copy_event(event, [effect], rows)
