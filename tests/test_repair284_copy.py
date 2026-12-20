from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.copy_value_types import COPIABLE_ORACLE_FIELD, CopySnapshot
from quorune.defined_token_faces import DEFINED_TOKEN_ACTIVE_FACE_FIELD
from quorune.entry_copy import copied_entry_preview, finalized_copy_event
from quorune.model import CardInstance
from quorune.replacement.face_status_copy import (
    CopyExpiry, CopyValueState, ENTRY_COPY_HISTORY_FIELD, ScopedCopyValues,
)
from quorune.replacement.operations import SetField
from quorune.semantic_runtime.entry_copy import _copy_form_view


class CopyReplayTests(TestCase):
    def test_repair284_copy_CopyReplayTests_preview(self):
        card = CardInstance("1", "R", "O", "Card", "A", "B", "exile")
        values = {COPIABLE_ORACLE_FIELD: "o", "mana_cost": "{R}", "keywords": ["Flying"]}
        event = NS(payload={"entry_copy": values, "object_ref": card.ref})
        preview = copied_entry_preview(card, NS(event=event))
        self.assertEqual(preview.annotations["copy_overrides"]["colors"], ["R"])
        self.assertEqual(preview.annotations["copy_overrides"]["keywords"], ["Flying"])
        event.payload["object_ref"] = "blink"
        with self.assertRaises(ValueError):
            copied_entry_preview(card, NS(event=event))
        self.assertNotIn("copy_overrides", card.annotations)

    def test_repair284_copy_CopyReplayTests_pair(self):
        values = {COPIABLE_ORACLE_FIELD: "o", "name": "One"}
        self.assertEqual(CopySnapshot(values).materialize(), values)
        with self.assertRaises(ValueError):
            CopySnapshot({**values, DEFINED_TOKEN_ACTIVE_FACE_FIELD: "back"})

    def test_acquired(self):
        card = CardInstance("1", "R", "O", "Card", "A", "B", "exile")
        values = {COPIABLE_ORACLE_FIELD: "o", "name": "One"}
        for baseline in (None, {"linked_exile": "private"}):
            scope = ScopedCopyValues(CopyValueState(baseline)).apply(
                CopyExpiry.FACE_DOWN, CopyValueState(values))
            if baseline is None:
                self.assertEqual(_copy_form_view(card, values, scope).annotations["copy_overrides"], values)
            else:
                with self.assertRaises(ValueError):
                    _copy_form_view(card, values, scope)

    def test_repair284_copy_CopyReplayTests_journal(self):
        def choice(key):
            return NS(effect_id=key, occurrence_id=key,
                      operations=(SetField("entry_copy", {"name": key}),))
        choices = [choice("a"), choice("b")]
        rows = [NS(event_id="e", effect_id=c.effect_id, path=()) for c in choices]
        event = NS(event_id="e", payload={"entry_copy": {"name": "b"}}, children=())
        for _ in range(2):
            self.assertIs(finalized_copy_event(event, choices, rows), event)
        choices[1].occurrence_id = "a"
        with self.assertRaises(ValueError):
            finalized_copy_event(event, choices, rows)
        choices[1].occurrence_id = "b"
        choices[0].operations += (SetField(ENTRY_COPY_HISTORY_FIELD, {"stale": True}),)
        with self.assertRaises(ValueError):
            finalized_copy_event(event, choices, rows)
