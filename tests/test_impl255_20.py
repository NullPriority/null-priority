"""CR 701.25b. The rules query owns the look expansion, never the response."""

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from quorune.replacement.immutable import FrozenMap
from quorune.rules.library_surveillance import (
    SurveilledCardResult,
    SurveilError,
    SurveilObjectIdentity,
    SurveilResult,
)
from quorune.rules.surveil_nonland_return import recovery_surveil_effect
from quorune.semantic_choices.context import ChoiceObjectView, SemanticChoiceContext
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.surveil import SurveilChoiceHandler


class SurveilWindowTests(unittest.TestCase):
    def setUp(self):
        self.handler = SurveilChoiceHandler()
        self.rows = {
            ref: ChoiceObjectView(
                ref=ref, object_id=f"object-{ref}", logical_object_id=f"logical-{ref}",
                printed_name=f"Card {ref}", owner="C", controller="C", zone="library",
            )
            for ref in ("one", "two", "three", "four")
        }
        self.query = Mock()
        self.query.library_refs.return_value = tuple(self.rows)
        self.query.object.side_effect = lambda ref, *, zones: self.rows[ref]
        self.query.additional_surveil_looks.return_value = 2
        self.context = SemanticChoiceContext(
            actor="C", stack_controller="C", stack_ref="S1", stack_label="Surveil",
            semantic_program_id="surveil", semantic_program_version=None,
            source_ref=None, card_ref=None, query=self.query,
        )
        self.instruction = {"op": "surveil", "player": "C", "count": 1}

    def complete(self, effect, *, top=(), graveyard=()):
        return self.handler.complete(
            SimpleNamespace(effect=FrozenMap(effect)),
            {"cards": {"top": list(top), "graveyard": list(graveyard)}},
            self.query,
        ).intents[0]

    def test_two_extra_cards_split_and_reorder_without_requery(self):
        prepared = self.handler.prepare(self.instruction, self.context)
        self.assertEqual(("one", "two", "three"), prepared.request.choice.legal_refs)
        reveal, = prepared.preparation_intents
        self.assertEqual(("one", "two", "three"), reveal.refs_top_first)
        self.assertEqual("C", reveal.viewer)
        self.query.additional_surveil_looks.side_effect = AssertionError("repeat look")
        intent = self.complete(
            prepared.continuation_effect, top=("three", "one"), graveyard=("two",),
        )
        self.query.additional_surveil_looks.assert_called_once_with("C")
        self.assertEqual(1, intent.requested_count)
        self.assertEqual(("three", "one"), intent.arrangement.top_top_first)
        self.assertEqual(("two",), intent.arrangement.graveyard_refs)
        self.assertEqual(
            ("logical-one", "logical-two", "logical-three"),
            tuple(identity.logical_object_id for identity in intent.arrangement.looked),
        )

    def test_truncated_or_extended_identity_prefix_is_not_a_valid_window(self):
        effect = dict(self.handler.prepare(self.instruction, self.context).continuation_effect)
        offered = tuple(effect["_looked_objects"])
        extra = {"object_id": "object-four", "logical_object_id": "logical-four", "ref": "four"}
        for identities in (offered[:1], offered[:2], (*offered, extra), (*offered[:2], extra)):
            with self.subTest(size=len(identities), last=identities[-1]["ref"]):
                # Even a perfect partition of the altered identities cannot
                # shrink the private offer or include the unseen next card.
                with self.assertRaisesRegex(SemanticChoiceError, "Surveil window"):
                    self.complete(
                        {**effect, "_looked_objects": identities},
                        graveyard=tuple(identity["ref"] for identity in identities),
                    )
        for amount in (True, None, 1, 2, 3.0, 4, 5):
            with self.subTest(amount=amount):
                with self.assertRaisesRegex(SemanticChoiceError, "Surveil window"):
                    self.complete(
                        {**effect, "_expanded_look_count": amount},
                        top=("three", "two", "one"),
                    )
        del effect["_expanded_look_count"]
        with self.assertRaisesRegex(SemanticChoiceError, "Surveil window"):
            self.complete(effect, top=("three", "two", "one"))

    def test_ordinary_checkpoint_uses_instructed_bound(self):
        self.query.additional_surveil_looks.return_value = 0
        prepared = self.handler.prepare(self.instruction, self.context)
        self.assertNotIn("_expanded_look_count", prepared.continuation_effect)
        intent = self.complete(prepared.continuation_effect, graveyard=("one",))
        self.assertEqual(("one",), intent.arrangement.graveyard_refs)
        with self.assertRaises(SemanticChoiceError):
            self.handler.prepare({**self.instruction, "_expanded_look_count": 3}, self.context)

    def test_single_arrival_recovery_declines_unsupported_expansion_before_reveal(self):
        with self.assertRaisesRegex(SemanticChoiceError, "Expanded Surveil recovery"):
            self.handler.prepare(recovery_surveil_effect("C"), self.context)
        self.query.object.assert_not_called()
        self.query.additional_surveil_looks.return_value = 0
        prepared = self.handler.prepare(recovery_surveil_effect("C"), self.context)
        self.assertEqual(("one",), prepared.request.choice.legal_refs)

    def test_result_bounds_arrivals_by_actual_looked_cards(self):
        first = SurveilledCardResult(
            SurveilObjectIdentity("obj1", "logical1", "one"), "graveyard", "new1",
        )
        extra = SurveilledCardResult(
            SurveilObjectIdentity("obj2", "logical2", "two"), "exile", "new2",
        )
        result = SurveilResult(
            player="C", requested_count=1, looked_count=2, cards=(extra, first),
        )
        self.assertEqual((extra, first), result.cards)
        for amount, cards in (
            (0, (extra,)), (1, (extra, first)), (2, (extra, extra)),
            (True, (first,)), (-1, ()), (2.0, ()), (2, ("one",)),
        ):
            with self.subTest(amount=amount, cards=cards):
                with self.assertRaises(SurveilError):
                    SurveilResult(
                        player="C", requested_count=1, looked_count=amount, cards=cards,
                    )

    def test_malformed_extra_rows_are_rejected_before_private_disclosure(self):
        original = self.rows["three"]
        for mutation in (
            {"owner": "B"},
            {"zone": "hand"},
            {"ref": "four"},
            {"object_id": "object-one"},
            {"logical_object_id": "logical-two"},
            {"logical_object_id": ""},
        ):
            with self.subTest(mutation=mutation):
                self.rows["three"] = replace(original, **mutation)
                with self.assertRaises(SemanticChoiceError):
                    self.handler.prepare(self.instruction, self.context)

    def test_partial_bonus_offers_only_remaining_cards(self):
        self.query.library_refs.return_value = ("one", "two")
        prepared = self.handler.prepare(self.instruction, self.context)
        self.assertEqual(("one", "two"), prepared.request.choice.legal_refs)
        self.assertEqual(2, prepared.continuation_effect["_expanded_look_count"])
        self.assertEqual(2, self.query.object.call_count)
        intent = self.complete(prepared.continuation_effect, top=("two", "one"))
        self.assertEqual(1, intent.requested_count)
        self.assertEqual(("two", "one"), intent.arrangement.top_top_first)
        self.assertEqual((), intent.arrangement.graveyard_refs)
        self.query.additional_surveil_looks.assert_called_once_with("C")
