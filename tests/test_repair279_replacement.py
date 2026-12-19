from dataclasses import replace
from unittest import TestCase

from quorune.replacement import (
    MultiplyAmount, ReplaceableEvent, ReplacementClass, ReplacementEffect,
    ReplacementEffectError, apply_replacement, replacement_choice,
)
from quorune.replacement.application import _nested_event_from_mapping
from quorune.replacement.composition_scope import RESULT_FIELD


class ReplacementTests(TestCase):
    def test_damage_rechecks_conditions(self):
        event = ReplaceableEvent("d", "damage", "A", {"amount": 2})
        effect = ReplacementEffect("double", "src", "damage", ReplacementClass.OTHER,
                                   conditions={"amount": {"eq": 2}},
                                   operations=(MultiplyAmount("amount", 2),), optional=True)
        offer = replacement_choice(event, (effect,))
        self.assertEqual(apply_replacement(offer, (effect,), "double").payload["amount"], 4)
        stale = replace(offer, event=replace(event, payload={"amount": 1}))
        for selection in ("double", "decline:double"):
            with self.assertRaises(ReplacementEffectError):
                apply_replacement(stale, (effect,), selection)
        self.assertEqual(event.payload["amount"], 2)

    def test_nested_copy_and_component_receipts(self):
        parent = ReplaceableEvent("parent", "zone.change", "A", {})
        def nested(**fields):
            return _nested_event_from_mapping(parent, {
                "kind": "zone.change", "payload": {"destination": "battlefield", **fields},
            }, suffix="1")

        self.assertEqual(nested().payload["destination"], "battlefield")
        for field in (RESULT_FIELD, "entry_copy", "entry_copy_form", "entry_copy_source",
                      "entry_linked_loyalty_emblem"):
            with self.assertRaisesRegex(ReplacementEffectError, "preselect"):
                nested(**{field: "forged"})
