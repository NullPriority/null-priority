"""Fixed expectations for declaration construction and legacy context precedence."""
from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from quorune.rules.activation_costs import FixedTapCostCandidate
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_runtime.bounce_exile_murdock_pick_runtime import (
    _extract_teamwork_context,
    build_teamwork_declaration,
)
from quorune.semantic_runtime.context import SemanticNodeError


class TeamworkHelperContractTests(unittest.TestCase):
    def test_construction_preserves_selection_order_identity_and_repeated_refs(self):
        first = SimpleNamespace(object_id="id1", ref="ref1", logical_object_id="id1@2", tapped=False)
        second = SimpleNamespace(object_id="id2", ref="ref2", tapped=True)
        state = SimpleNamespace(cards={"id1": first, "id2": second})
        declaration = build_teamwork_declaration(state, "p1", 4, ("ref2", "id1", "ref2"))
        self.assertEqual(declaration, TeamworkDeclaration(4, True, (
            FixedTapCostCandidate("id2", "ref2", "id2"),
            FixedTapCostCandidate("id1", "ref1", "id1@2"),
            FixedTapCostCandidate("id2", "ref2", "id2"),
        )))
        self.assertFalse(first.tapped)
        self.assertTrue(second.tapped)

    def test_empty_declaration_and_unknown_reference_keep_their_original_results(self):
        state = SimpleNamespace(cards={})
        self.assertEqual(build_teamwork_declaration(state, "p1", 0, (None, "", 0, False)),
                         TeamworkDeclaration(0, False, ()))
        with self.assertRaises(ValueError) as caught:
            build_teamwork_declaration(state, "p1", 4, ("missing",))
        self.assertEqual(str(caught.exception), "Unknown teamwork creature: missing")

    def test_typed_raw_declaration_returns_object_ids_before_reading_item_context(self):
        identity = FixedTapCostCandidate("id1", "ref1", "id1@2")
        raw = {"teamwork_declaration": TeamworkDeclaration(4, True, (identity,)),
               "teamwork_already_paid": True}
        item = SimpleNamespace(context={"teamwork_declaration": TeamworkDeclaration(9, False, ())})
        self.assertEqual(_extract_teamwork_context(item, raw, 4), (True, ("id1",), True))

    def test_untyped_item_context_overrides_only_present_fields(self):
        raw = {"used_teamwork": False, "teamwork_refs": ("raw",), "teamwork_already_paid": False}
        item = SimpleNamespace(context={"used_teamwork": True, "teamwork_refs": ("context",),
                                        "teamwork_already_paid": True})
        self.assertEqual(_extract_teamwork_context(item, raw, 4), (True, ("context",), True))
        item.context = {"teamwork_refs": ()}
        self.assertEqual(_extract_teamwork_context(item, raw, 4), (False, ("raw",), False))
        self.assertEqual(raw["teamwork_refs"], ("raw",))

    def test_typed_context_threshold_mismatch_preserves_error_class_and_text(self):
        item = SimpleNamespace(context={"teamwork_declaration": TeamworkDeclaration(6, False, ())})
        with self.assertRaises(SemanticNodeError) as caught:
            _extract_teamwork_context(item, {"used_teamwork": True}, 4)
        self.assertEqual(str(caught.exception), "TeamworkDeclaration threshold mismatch: expected 4, got 6")

    def test_untyped_coercion_and_nonmapping_context_keep_their_existing_boundaries(self):
        raw = {"used_teamwork": "yes", "teamwork_refs": (None, "", 5), "teamwork_already_paid": []}
        self.assertEqual(_extract_teamwork_context(SimpleNamespace(context=[]), raw, 4),
                         (True, ("5",), False))
        mocked = MagicMock(spec=dict)
        mocked.__contains__.return_value = True
        mocked.__getitem__.return_value = True
        mocked.get.return_value = None
        self.assertEqual(_extract_teamwork_context(SimpleNamespace(context=mocked), {}, 4),
                         (False, (), False))
        self.assertEqual(_extract_teamwork_context(None, {}, 4), (False, (), False))


if __name__ == "__main__":
    unittest.main()
