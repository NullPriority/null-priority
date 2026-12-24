import unittest
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import patch

from quorune.replacement.application import _nested_event_from_mapping, _apply_operation
from quorune.replacement.model import EntryReplacementScope, ReplaceableEvent, ReplacementEffectError
from quorune.replacement.operations import SetField
from quorune.semantic_runtime import zone_replacement_inputs as inputs


class EntryTests(unittest.TestCase):
    def test_library_scope(self):
        scope = EntryReplacementScope(("a", "b"), ("a", "b"))
        event = ReplaceableEvent("root", "zone.change", "p", {}, entry_scope=scope)

        def nested(card, **payload):
            return _nested_event_from_mapping(event, {
                "kind": "counter.place", "payload": {"effect_generated": False},
                "children": [{"kind": "zone.change", "payload": payload,
                              "affected_object": {"object_id": card, "owner": "p", "controller": None}}],
            }, suffix="1")

        for card in scope.entering_from_library:
            for fields in ({}, {"origin": "hand"}, {"origin": "library"}):
                with self.assertRaisesRegex(ReplacementEffectError, "entering card"):
                    nested(card, **fields)
        result = nested("c", origin="library")
        self.assertTrue(result.payload["effect_generated"])
        self.assertEqual(result.children[0].entry_scope, scope)
        self.assertEqual(result, nested("c", origin="library"))

    def test_declined_donor(self):
        from quorune.entry_designations import ENTRY_DESIGNATION_HANDLER_ID

        def choose(donor):
            payload = dict(object_ref="subject", origin="hand", destination="battlefield",
                           entry_copy_form="form", entry_copy_source=donor)
            event = ReplaceableEvent("root", "zone.change", "p", payload)
            _apply_operation(event, payload, [], None, SetField("entry_chosen_faction", "Khans"),
                             effect_id=f"copied-entry:{donor}:{ENTRY_DESIGNATION_HANDLER_ID}:subject:1:Khans:form")
            return payload["entry_chosen_faction"]

        self.assertEqual(choose("source"), "Khans")
        with self.assertRaises(ReplacementEffectError):
            choose("declined")

    def test_selected_face(self):
        @dataclass
        class Card:
            active_face: str
            annotations: dict

        card = Card("Front", {})
        record = SimpleNamespace(faces=({"name": "Front"}, {"name": "Back"}))
        host = SimpleNamespace(card_record=lambda _: record)
        with patch.object(inputs, "conditional_counter_entry_types", return_value=("land",)) as project, patch(
            "quorune.semantic_runtime.impending.prospective_impending_entry_types", return_value=()
        ):
            for name in ("Front", "Back"):
                fields = inputs.subject_entry_counter_fields(
                    host, card, "battlefield", "p", {"name": name}, ({"creature"},),
                    (SimpleNamespace(required_entry_type="land"),),
                )
                self.assertEqual(project.call_args.kwargs["entry_face"], name)
                self.assertEqual(fields["object_types"], ("land",))
                self.assertEqual(card.active_face, "Front")
