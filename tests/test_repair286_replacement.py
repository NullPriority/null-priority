"""CR 614.12 and 614.13b within a simultaneous replacement batch."""
from dataclasses import replace
import unittest

from quorune.entry_designations import ENTRY_DESIGNATION_HANDLER_ID
from quorune.replacement import (
    AffectedObject, EntryReplacementScope, ReplaceableEvent, ReplacementEffectError,
    ReplacementEventBatch, advance_replacement_batch, apply_replacement, replacement_choice,
)
from quorune.replacement.operations import SetField
from quorune.semantic_runtime.zone_replacements import _printed_designations
from tests.test_replacement_event_tree import effect


class EntryRules(unittest.TestCase):
    def test_cross_root_library_reuse(self):
        scope = EntryReplacementScope(("a", "b"), ("a", "b"))
        roots = tuple(ReplaceableEvent(
            event_id=key, kind="zone.change", affected_player=seat, entry_scope=scope,
            payload={"object_ref": key, "destination": "battlefield", "origin": "library"},
        ) for key, seat in zip("ab", "AB"))
        batch = ReplacementEventBatch("simultaneous", roots, ("A", "B"))

        def move(key, card):
            return effect("move-" + key, "zone.change", {"op": "nested_event", "event": {
                "kind": "zone.change", "affected_object": AffectedObject(card, "A").to_dict(),
                "payload": {"origin": "library", "destination": "exile"},
            }}, conditions={"object_ref": {"eq": key}})

        before = batch.to_dict()
        for invalid in ("a", "b", "top"):
            with self.assertRaises(ReplacementEffectError):
                advance_replacement_batch(batch, (move("a", "top"), move("b", invalid)))
            self.assertEqual(before, batch.to_dict())
        effects = (move("a", "top"), move("b", "next"))
        result = advance_replacement_batch(batch, effects).batch
        self.assertEqual(["top", "next"], [e.children[0].affected_object.object_id for e in result.events])
        self.assertEqual(result.to_dict(), advance_replacement_batch(batch, reversed(effects)).batch.to_dict())

    def test_declining_later_copy_preserves_donor(self):
        original = ReplaceableEvent(event_id="entry", kind="zone.change", affected_player="A",
            payload={"object_ref": "clone", "destination": "battlefield", "origin": "hand"})
        copied = replace(original, payload={**original.payload, "entry_copy_form": "form",
                                            "entry_copy_source": "donor"})
        again = replace(effect("again", "zone.change", {"op": "set", "field": "entry_copy_source",
                        "value": "other"}, optional=True),
                        decline_operations=(SetField("entry_copy_source", "declined"),))
        def decline(event):
            return apply_replacement(replacement_choice(event, (again,)), (again,), "decline:again")
        self.assertEqual("declined", decline(original).payload["entry_copy_source"])
        kept = decline(copied)
        self.assertEqual("donor", kept.payload["entry_copy_source"])
        self.assertIsNone(replacement_choice(kept, (again,)))
        component = f"{ENTRY_DESIGNATION_HANDLER_ID}:clone:pair:Temur"
        printed = effect(component, "zone.change", {"op": "set", "field": "entry_chosen_jeskai_temur_faction",
                                                   "value": "Temur"})
        options = _printed_designations((printed,), copy_possible=True)
        self.assertIsNotNone(replacement_choice(original, options))
        self.assertIsNone(replacement_choice(kept, options))
        donor = replace(printed, effect_id=f"copied-entry:donor:{component}:form")
        selected = apply_replacement(replacement_choice(kept, (donor,)), (donor,), donor.effect_id)
        self.assertEqual("Temur", selected.payload["entry_chosen_jeskai_temur_faction"])
