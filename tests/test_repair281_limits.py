"""Replacement application boundaries for CR 614.13b and 614.16."""

import unittest

from quorune.replacement.application import apply_replacement
from quorune.replacement.applicability import replacement_choice
from quorune.replacement.model import (
    AffectedObject, EntryReplacementScope, ReplaceableEvent, ReplacementEffectError,
)
from quorune.replacement.operations import MultiplyTokenCreation, ReplaceCreatureTokenDefinition
from quorune.replacement_effects import ReplacementEventBatch, advance_replacement_batch, resolve_replacement_batch
from tests.test_replacement_event_tree import effect


def proposal():
    return ReplaceableEvent(
        event_id="create", kind="token.create", affected_player="A",
        entry_scope=EntryReplacementScope(("first", "second"), ("first", "second")),
        payload={
            "effect_generated": False, "created_types": ["creature"], "created_subtypes": ["bird"],
            "tokens": [{"quantity": 1, "name": "Bird", "characteristics": {"type_line": "Token Creature - Bird"}}],
        },
    )


class LimitsTests(unittest.TestCase):
    def test_addition_reopens_effect_only_choice_and_replays(self):
        event = proposal()
        gated = effect("second", "token.create", MultiplyTokenCreation(2, "double", "gate"),
                       conditions={"effect_generated": {"eq": True}})
        first = effect("first", "token.create", MultiplyTokenCreation(2, "double", "open"))
        self.assertIsNone(replacement_choice(event, (gated,)))
        batch = ReplacementEventBatch("create", (event,), ("A", "B"))
        progress = advance_replacement_batch(batch, (gated, first))
        self.assertIsNone(progress.pending)
        result = progress.batch.events[0]
        self.assertEqual(("first", "second"), result.applied_effects)
        self.assertEqual(4, len(result.payload["tokens"]))
        self.assertIs(False, event.payload["effect_generated"])
        replay = resolve_replacement_batch(batch, (first, gated), selections=progress.batch.journal)
        self.assertEqual(progress.batch.to_dict(), replay.to_dict())

    def test_definition_keeps_library_scope_for_subsequent_move(self):
        event = proposal()
        change = effect("define", "token.create", ReplaceCreatureTokenDefinition(
            "Angel", {"type_line": "Token Creature - Angel"}, "angel", "source",
        ))
        changed = apply_replacement(replacement_choice(event, (change,)), (change,), "define")
        self.assertEqual(event.entry_scope, changed.entry_scope)
        self.assertIs(False, changed.payload["effect_generated"])

        def move(card, destination):
            nested = effect("move", "token.create", {"op": "nested_event", "event": {
                "kind": "zone.change", "affected_object": AffectedObject(card, "A").to_dict(),
                "payload": {"origin": "library", "destination": destination},
            }})
            return apply_replacement(replacement_choice(changed, (nested,)), (nested,), "move")

        for destination in ("exile", "graveyard"):
            for card in ("first", "second"):
                with self.assertRaisesRegex(ReplacementEffectError, "entering card"):
                    move(card, destination)
            self.assertEqual("other", move("other", destination).children[0].affected_object.object_id)
            self.assertEqual((), changed.children)
