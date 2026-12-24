import unittest
from dataclasses import replace

from quorune.replacement.application import apply_replacement
from quorune.replacement.applicability import replacement_choice
from quorune.replacement.model import AffectedObject, ReplacementEffectError
from quorune.replacement.operations import MultiplyTokenCreation, ReplacePredefinedArtifactTokenSet
from quorune.replacement_effects import ReplacementEventBatch, advance_replacement_batch, resolve_replacement_batch
from tests.test_repair281_limits import proposal
from tests.test_replacement_event_tree import effect


class ArtifactExpansionTests(unittest.TestCase):
    def test_expansion_reopens_gate_and_keeps_scope(self):
        event = replace(proposal(), payload={
            "effect_generated": False, "created_types": ["artifact"], "created_subtypes": ["food"],
            "tokens": [{"quantity": 2, "name": "Food", "characteristics": {"type_line": "Token Artifact - Food"}}],
        })
        expand = effect("expand", "token.create", ReplacePredefinedArtifactTokenSet("expand", "source"))
        gated = effect("double", "token.create", MultiplyTokenCreation(2, "double", "gate"),
                       conditions={"effect_generated": {"eq": True}})
        self.assertIsNone(replacement_choice(event, (gated,)))
        batch = ReplacementEventBatch("create", (event,), ("A", "B"))
        result = advance_replacement_batch(batch, (expand, gated)).batch
        changed = result.events[0]
        self.assertEqual(("expand", "double"), changed.applied_effects)
        self.assertEqual(12, sum(member["quantity"] for member in changed.payload["tokens"]))
        self.assertIs(False, event.payload["effect_generated"])
        self.assertEqual(event.entry_scope, changed.entry_scope)
        replay = resolve_replacement_batch(batch, (gated, expand), selections=result.journal)
        self.assertEqual(result.to_dict(), replay.to_dict())
        move = effect("move", "token.create", {"op": "nested_event", "event": {
            "kind": "zone.change", "affected_object": AffectedObject("second", "A").to_dict(),
            "payload": {"origin": "library", "destination": "graveyard"},
        }})
        with self.assertRaisesRegex(ReplacementEffectError, "entering card"):
            apply_replacement(replacement_choice(changed, (move,)), (move,), "move")
        self.assertEqual((), changed.children)
