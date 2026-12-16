import unittest
from types import SimpleNamespace

from quorune.fixed_top_exile import FIXED_TOP_EXILE_OFFER_OPERATION, type_grant_instruction
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.targeted_exile_land_entry import (
    _entry_candidates, _fingerprint, complete_targeted_exile_land_entry,
)


class TopExileTypeLandTests(unittest.TestCase):
    def test_only_one_current_land_from_captured_exile_batch(self):
        def land(ref):
            return SimpleNamespace(ref=ref, zone="exile", physical_card=True, face_down=False,
                                   types=("land",), owner="a", known_to_actor=True,
                                   object_id=ref, logical_object_id=f"{ref}@1", printed_name="Island")

        cards = {ref: land(ref) for ref in ("one", "two", "unrelated")}
        query = SimpleNamespace(
            active_seats=("a", "b"), object=lambda ref, zones: cards[ref],
            stack_object=lambda ref: SimpleNamespace(controller="a", targets=()),
        )
        effect = {"op": FIXED_TOP_EXILE_OFFER_OPERATION, "instruction": type_grant_instruction("a"),
                  "results": [{"owner": "a", "identity": {
                      "object_id": ref, "ref": ref, "logical_object_id": f"{ref}@1",
                  }} for ref in ("one", "two")]}
        candidates = _entry_candidates(query, effect, "stack")
        fingerprint = _fingerprint(candidates)

        def submit(*refs):
            return complete_targeted_exile_land_entry(
                effect, {"objects": refs}, query, stack_ref="stack", fingerprint=fingerprint,
            )

        self.assertTrue(submit("one").prepend_effects)
        self.assertFalse(submit().prepend_effects)
        with self.assertRaises(SemanticChoiceError):
            submit("one", "two")
        with self.assertRaises(SemanticChoiceError):
            submit("unrelated")
        cards["one"].logical_object_id = "one@3"
        with self.assertRaises(SemanticChoiceError):
            submit("one")
