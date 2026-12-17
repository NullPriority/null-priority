import unittest
from dataclasses import replace

from quorune.replacement.application import (
    ReplaceableEvent, ReplacementEffectError, AffectedObject, EntryReplacementScope,
    EXILE_LINK_FIELD, _nested_event_from_mapping,
)
from quorune.replacement.ordering import _replace_event_at_path
from quorune.semantic_runtime.token_replacements import (
    SemanticNodeError, TokenCreationOrigin, token_creation_replacement_event,
)


class ReplacementProposalTests(unittest.TestCase):
    def test_nested_entry_outcomes(self):
        root = ReplaceableEvent("parent", "draw", "A", {})
        move = {"kind": "zone.change", "affected_object": AffectedObject("x", "A").to_dict()}
        payload = {"origin": "hand", "destination": "battlefield"}
        child = _nested_event_from_mapping(root, dict(move, payload=payload), suffix="1")
        self.assertEqual(child.affected_object.object_id, "x")
        for key in ("entry_chosen_opponent", "entry_chosen_number", "entry_copy_form",
                    "entry_chosen_faction", EXILE_LINK_FIELD):
            with self.subTest(key=key), self.assertRaises(ReplacementEffectError):
                _nested_event_from_mapping(root, dict(move, payload={**payload, key: "B"}), suffix="1")

    def test_late_sibling_move(self):
        scope = EntryReplacementScope(("a", "b"), ("a", "b"))
        root = ReplaceableEvent("parent", "draw", "A", {}, entry_scope=scope)

        def move(subject, suffix):
            return _nested_event_from_mapping(root, {
                "kind": "zone.change", "affected_object": AffectedObject(subject, "A").to_dict(),
                "payload": {"origin": "library", "destination": "exile"},
            }, suffix=suffix)

        for subject in ("a", "b"):
            with self.assertRaises(ReplacementEffectError):
                move(subject, "1")
        branch = replace(root, event_id="branch")
        tree = replace(root, children=(move("c", "1"), branch))
        valid = _replace_event_at_path(tree, (1,), replace(branch, children=(move("d", "2"),)))
        self.assertEqual(valid.children[1].children[0].affected_object.object_id, "d")
        with self.assertRaises(ReplacementEffectError):
            _replace_event_at_path(tree, (1,), replace(branch, children=(move("c", "2"),)))
        self.assertEqual(tree.children[1].children, ())

    def test_token_origin(self):
        args = dict(event_id="tokens", controller="B", created_types=("artifact",),
                    created_subtypes=(), origin=TokenCreationOrigin.NONEFFECT)
        root = token_creation_replacement_event(**args, tokens=[{"name": "Food"}])
        child = _nested_event_from_mapping(root, {"kind": "token.create",
            "payload": {"tokens": [{"name": "Food"}], "effect_generated": False}}, suffix="1")
        self.assertIs(child.payload["effect_generated"], True)
        self.assertIs(root.payload["effect_generated"], False)
        with self.assertRaises(SemanticNodeError):
            token_creation_replacement_event(**args, tokens=[{"replacement_component": {}}])
