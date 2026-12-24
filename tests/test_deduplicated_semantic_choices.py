"""Manual boundary expectations for the distinct legacy response codecs."""
from __future__ import annotations

import unittest
from types import MappingProxyType
from unittest.mock import MagicMock

from quorune.semantic_choices.bounce_exile_02_choices import (
    _extract_optional_ref as optional_with_card_alias,
)
from quorune.semantic_choices.bounce_exile_05_choices import (
    _extract_single_ref as single_value_ref,
    _extract_single_value as bounce_single_value,
)
from quorune.semantic_choices.combat_triggers_02_choices import (
    _extract_optional_ref as optional_target_first,
)
from quorune.semantic_choices.combat_triggers_08_choices import (
    _extract_ref_tuple as string_ref_tuple,
)
from quorune.semantic_choices.combat_triggers_enlarge_crypt_choices import (
    _extract_single_ref as single_target_ref,
)
from quorune.semantic_choices.combat_triggers_sokenzan_blessed_choices import (
    _extract_multi_refs as multi_refs,
)
from quorune.semantic_choices.damage_removal_01_choices import (
    _extract_str_tuple as coerced_str_tuple,
)
from quorune.semantic_choices.damage_removal_11_choices import (
    _extract_single_ref as first_stripped_ref,
)
from quorune.semantic_choices.damage_removal_14_choices import (
    _extract_single_value as damage_single_value,
)
from quorune.semantic_choices.damage_removal_16_choices import (
    _extract_optional_ref as optional_chosen_first,
    _resolve_source_ids as resolve_damage_source_ids,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.static_control_moonlight_pirated_choices import (
    _extract_single_ref as static_single_value,
)
from quorune.semantic_choices.tokens_counters_02_choices import (
    _extract_single_value as counter_single_value,
)
from quorune.semantic_choices.tokens_counters_08_choices import (
    _resolve_source_ids as resolve_counter_source_ids,
)
from quorune.semantic_choices.tokens_counters_14_choices import (
    _extract_single_ref as trigger_single_value,
)


class SemanticResponseCodecContractTests(unittest.TestCase):
    def test_typing_mapping_checks_reject_spec_mocks_and_spoofed_classes(self):
        class DictSpoof:
            @property
            def __class__(self):
                return dict

            def __contains__(self, key):
                return True

            def __getitem__(self, key):
                return "spoofed"

            def get(self, key, default=None):
                return "spoofed"

        mocked = MagicMock(spec=dict)
        mocked.__contains__.return_value = True
        mocked.__getitem__.return_value = "spoofed"
        mocked.get.return_value = "spoofed"
        readers = (
            single_value_ref, single_target_ref, optional_with_card_alias,
            optional_chosen_first, optional_target_first, string_ref_tuple,
            coerced_str_tuple, first_stripped_ref, multi_refs,
        )
        for response in (mocked, DictSpoof()):
            for reader in readers:
                with self.subTest(response=type(response).__name__, reader=reader.__name__):
                    with self.assertRaises(SemanticChoiceError):
                        reader(response, "pick")

    def test_single_ref_recursion_keeps_key_precedence_and_exact_string_values(self):
        response = {"pick": {"values": ["  selected  "]}, "selected_refs": ["later"]}
        self.assertEqual(single_value_ref(response, "pick"), "  selected  ")
        self.assertEqual(single_value_ref({"refs": ["first"], "value": "later"}, "pick"), "first")
        self.assertEqual(single_value_ref("", "pick"), "")

    def test_single_ref_does_not_skip_a_present_malformed_first_key(self):
        with self.assertRaises(SemanticChoiceError) as caught:
            single_value_ref({"pick": None, "value": "later"}, "pick")
        self.assertEqual(str(caught.exception), "Expected single object ref for 'pick', got None")
        with self.assertRaises(SemanticChoiceError) as caught:
            single_value_ref(["a", "b"], "pick")
        self.assertEqual(str(caught.exception), "Expected single object ref for 'pick', got ['a', 'b']")

    def test_single_text_value_uses_the_first_present_alias_and_keeps_its_error(self):
        readers = {
            "bounce": bounce_single_value,
            "damage": damage_single_value,
            "static": static_single_value,
            "counter": counter_single_value,
            "trigger": trigger_single_value,
        }
        for family, reader in readers.items():
            with self.subTest(family=family):
                selected = ["  selected  "]
                response = {"pick": {"values": selected}, "selected_refs": ["later"]}
                self.assertEqual(reader(response, field_name="pick"), "  selected  ")
                self.assertEqual(response, {
                    "pick": {"values": ["  selected  "]}, "selected_refs": ["later"],
                })
                aliases = MappingProxyType({"refs": ("first",), "choice": "later"})
                self.assertEqual(reader(aliases, "pick"), "first")
                self.assertEqual(reader("", "pick"), "")
                with self.assertRaises(SemanticChoiceError) as caught:
                    reader({"pick": {"value": [False]}, "refs": ["later"]}, "pick")
                self.assertEqual(str(caught.exception), "Expected single value for 'pick', got [False]")

    def test_target_alias_codec_has_its_own_key_set_and_order(self):
        response = {"target_ref": "target", "object_ref": "object", "selected_refs": ["selected"]}
        self.assertEqual(single_target_ref(response, "pick"), "target")
        self.assertEqual(single_target_ref({"target": {"creature_ref": "creature"}}, "pick"), "creature")
        with self.assertRaises(SemanticChoiceError) as caught:
            single_target_ref({"values": ["value"]}, "pick")
        self.assertEqual(str(caught.exception), "Unsupported single-ref response: dict")
        with self.assertRaises(SemanticChoiceError):
            single_value_ref({"target": "target"}, "pick")

    def test_optional_ref_variants_keep_their_conflicting_alias_precedence(self):
        response = {"target_ref": "target", "chosen_ref": "chosen", "card_ref": "card"}
        self.assertEqual(optional_with_card_alias(response, "pick"), "target")
        self.assertEqual(optional_chosen_first(response, "pick"), "chosen")
        self.assertEqual(optional_target_first(response, "pick"), "target")
        self.assertEqual(optional_with_card_alias({"card_ref": "card"}, "pick"), "card")
        self.assertIsNone(optional_chosen_first({"card_ref": "card"}, "pick"))
        self.assertIsNone(optional_target_first({"card_ref": "card"}, "pick"))

    def test_optional_ref_variants_keep_sequence_coercion_and_empty_results(self):
        for reader in (optional_with_card_alias, optional_chosen_first, optional_target_first):
            with self.subTest(reader=reader.__name__):
                self.assertEqual(reader([None, 0, "later"], "pick"), "0")
                self.assertEqual(reader([False, "later"], "pick"), "False")
                self.assertIsNone(reader([], "pick"))
                self.assertIsNone(reader("", "pick"))
                self.assertIsNone(reader(None, "pick"))
                self.assertIsNone(reader({"unknown": "value"}, "pick"))
                self.assertIsNone(reader({"pick": None, "refs": ["later"]}, "pick"))
                with self.assertRaises(SemanticChoiceError) as caught:
                    reader(42, "pick")
                self.assertEqual(str(caught.exception), "Unsupported choice response: int")

    def test_optional_explicit_decline_does_not_override_a_selected_field(self):
        self.assertIsNone(optional_chosen_first({"decline": True}, "pick"))
        self.assertIsNone(optional_chosen_first({"skip": True}, "pick"))
        self.assertEqual(optional_chosen_first({"pick": "selected", "decline": True}, "pick"), "selected")

    def test_strict_ref_tuple_keeps_order_duplicates_and_empty_entries(self):
        self.assertEqual(string_ref_tuple({"value": {"refs": ["b", "", "b", "a"]}}, "pick"), ("b", "", "b", "a"))
        self.assertEqual(string_ref_tuple("", "pick"), ())
        self.assertEqual(string_ref_tuple(None, "pick"), ())
        self.assertEqual(string_ref_tuple("  a  ", "pick"), ("  a  ",))
        with self.assertRaises(SemanticChoiceError) as caught:
            string_ref_tuple(["a", 1], "pick")
        self.assertEqual(str(caught.exception), "Expected string refs for 'pick', got ['a', 1]")
        with self.assertRaises(SemanticChoiceError) as caught:
            string_ref_tuple({"unknown": "a"}, "pick")
        self.assertEqual(str(caught.exception), "Expected ref list response for 'pick', got dict")

    def test_recursive_str_tuple_keeps_coercion_and_only_supplied_field_names(self):
        self.assertEqual(coerced_str_tuple([None, "", 0, False, " a ", "a"]), ("0", "False", " a ", "a"))
        response = {"pick": {"fallback": ["first", "second"]}, "fallback": ["later"]}
        self.assertEqual(coerced_str_tuple(response, "pick", "fallback"), ("first", "second"))
        self.assertEqual(coerced_str_tuple({"refs": ["a"]}, "pick"), ())
        self.assertEqual(coerced_str_tuple({"refs": ["a"]}), ())
        with self.assertRaises(SemanticChoiceError) as caught:
            coerced_str_tuple(1, "pick")
        self.assertEqual(str(caught.exception), "Unsupported choice response: int")

    def test_first_stripped_ref_keeps_default_field_and_first_nonempty_recursion(self):
        self.assertEqual(first_stripped_ref([None, " ", {"refs": [" a ", "b"]}]), "a")
        self.assertEqual(first_stripped_ref({"target_ref": " target ", "selected_ref": "selected"}), "target")
        self.assertEqual(first_stripped_ref(None), "")
        self.assertEqual(first_stripped_ref({"decline": True}), "")
        self.assertEqual(first_stripped_ref({"unknown": "a"}), "")
        self.assertEqual(first_stripped_ref({"target_ref": "", "refs": ["later"]}), "")
        with self.assertRaises(SemanticChoiceError) as caught:
            first_stripped_ref(1)
        self.assertEqual(str(caught.exception), "Unsupported choice response: int")

    def test_multi_ref_decline_words_are_only_special_for_the_scalar_form(self):
        for value in ("", "none", "NONE", "Decline"):
            self.assertEqual(multi_refs(value, "pick"), ())
        self.assertEqual(multi_refs(" none ", "pick"), (" none ",))
        self.assertEqual(multi_refs(["none", "", "a", "a"], "pick"), ("none", "", "a", "a"))
        self.assertEqual(multi_refs({"values": {"choice": ["b", "a"]}}, "pick"), ("b", "a"))
        with self.assertRaises(SemanticChoiceError) as caught:
            multi_refs(["a", 1], "pick")
        self.assertEqual(str(caught.exception), "Multi-ref response entries must be strings")
        with self.assertRaises(SemanticChoiceError) as caught:
            multi_refs({"unknown": "a"}, "pick")
        self.assertEqual(str(caught.exception), "Unsupported multi-ref response: dict")


from collections.abc import Mapping as ChoiceContractMapping
from types import SimpleNamespace
from unittest.mock import patch

from quorune.semantic_choices import bounce_exile_05_choices as choice_owner
from quorune.semantic_choices.model import SemanticChoiceRequest


class _ObservedChoiceEffect(ChoiceContractMapping):
    def __init__(self, events, *, copy_error=None):
        self.data = {"controller": "P1", "source_ref": "spell", "retained": ["original"]}
        self.events = events
        self.copy_error = copy_error

    def __getitem__(self, key):
        return self.data[key]

    def __iter__(self):
        return iter(self.data)

    def __len__(self):
        return len(self.data)

    def keys(self):
        self.events.append("copy_effect")
        if self.copy_error is not None:
            raise self.copy_error
        return self.data.keys()


class SemanticChoiceRequestPreparationTests(unittest.TestCase):
    def _prepare(self, effect, refs=("creature-2", "creature-1")):
        with patch.object(choice_owner, "legal_battlefield_creatures", return_value=refs):
            return choice_owner.SparkOfCreativityChoiceHandler().prepare(
                object(), SimpleNamespace(controller="fallback", ref="fallback-spell"), effect,
            )

    def test_request_keeps_ordered_choices_context_and_independent_continuation(self):
        effect = {"controller": "P1", "source_ref": "spell", "retained": ["original"]}
        result = self._prepare(effect)
        self.assertEqual(result.request.prompt, "Spark of Creativity: Choose target creature.")
        self.assertEqual(result.request.choice.field_name, "target_ref")
        self.assertEqual(result.request.choice.legal_refs, ("creature-2", "creature-1"))
        self.assertEqual(result.request.choice.zones, ("battlefield",))
        self.assertEqual((result.request.choice.minimum, result.request.choice.maximum), (1, 1))
        self.assertEqual(dict(result.request.public_context), {
            "card_name": "Spark of Creativity",
            "capability": "spell.spark_of_creativity.exile_top_damage_or_play",
            "controller": "P1", "source_ref": "spell",
        })
        self.assertEqual(result.preparation_intents, ())
        self.assertIsNone(result.auto_continue)
        effect["retained"].append("later")
        effect["source_ref"] = "changed"
        self.assertEqual(result.continuation_effect["retained"], ("original",))
        self.assertEqual(result.continuation_effect["source_ref"], "spell")

    def test_request_validation_precedes_continuation_copy(self):
        events = []
        original = SemanticChoiceRequest.__post_init__

        def validate(request):
            events.append("validate_request")
            original(request)

        with patch.object(SemanticChoiceRequest, "__post_init__", validate):
            self._prepare(_ObservedChoiceEffect(events))
        self.assertEqual(events, ["validate_request", "copy_effect"])

    def test_rejected_request_does_not_copy_continuation(self):
        events = []

        def reject(request):
            events.append("reject_request")
            raise SemanticChoiceError("request rejected")

        effect = _ObservedChoiceEffect(events, copy_error=AssertionError("copy must not run"))
        with patch.object(SemanticChoiceRequest, "__post_init__", reject):
            with self.assertRaisesRegex(SemanticChoiceError, "^request rejected$"):
                self._prepare(effect)
        self.assertEqual(events, ["reject_request"])

    def test_copy_failure_occurs_after_request_validation(self):
        events = []
        original = SemanticChoiceRequest.__post_init__

        def validate(request):
            events.append("validate_request")
            original(request)

        effect = _ObservedChoiceEffect(events, copy_error=RuntimeError("copy rejected"))
        with patch.object(SemanticChoiceRequest, "__post_init__", validate):
            with self.assertRaisesRegex(RuntimeError, "^copy rejected$"):
                self._prepare(effect)
        self.assertEqual(events, ["validate_request", "copy_effect"])

    def test_invalid_choice_stops_before_request_and_effect_copy(self):
        events = []
        effect = _ObservedChoiceEffect(events, copy_error=AssertionError("copy must not run"))
        with patch.object(SemanticChoiceRequest, "__post_init__", side_effect=AssertionError("request must not run")):
            with self.assertRaisesRegex(SemanticChoiceError, "legal refs must be unique"):
                self._prepare(effect, ("duplicate", "duplicate"))
        self.assertEqual(events, [])

    def test_empty_candidates_keep_automatic_path_without_copy(self):
        events = []
        effect = _ObservedChoiceEffect(events, copy_error=AssertionError("copy must not run"))
        with patch.object(SemanticChoiceRequest, "__post_init__", side_effect=AssertionError("request must not run")):
            result = self._prepare(effect, ())
        self.assertIsNone(result.request)
        self.assertEqual(result.auto_continue.reason, "no_legal_creatures")
        self.assertEqual(dict(result.continuation_effect), {})
        self.assertEqual(result.preparation_intents, ())
        self.assertEqual(events, [])

    def test_ui_discovery_retains_both_local_choice_shapes_and_request_trace(self):
        from scripts.ui_choice_discovery import discover

        summary = discover("tragic-lesson-contract", choice_owner.TragicLessonChooseHandler(), {"ref", "select"})
        self.assertEqual(summary["status"], "source_candidate")
        self.assertTrue(summary["request_sites"])
        self.assertEqual(sorted(row["model"] for row in summary["variants"]), ["ObjectChoice", "ScalarChoice"])
        fields = {field["name"] for row in summary["variants"] for field in row["candidate_fields"]}
        self.assertEqual(fields, {"card_ref", "action"})
        self.assertNotIn("request_not_traced", summary["review"])


class ChoiceSourceIdentifiersContractTests(unittest.TestCase):
    readers = (resolve_damage_source_ids, resolve_counter_source_ids)

    def test_supplied_or_empty_pair_skips_current_state(self):
        class UnreadableContext:
            @property
            def state(self):
                raise AssertionError("source identifiers are already determined")

        context = UnreadableContext()
        for reader in self.readers:
            self.assertEqual(
                reader({"_source_ref": "explicit-ref", "_source_object_id": "explicit-id"}, context),
                ("explicit-id", "explicit-ref"),
            )
            self.assertEqual(reader({}, context), ("", ""))

    def test_only_missing_identifier_is_filled_by_current_card_lookup(self):
        card = SimpleNamespace(object_id="card-id", ref="card-ref")
        context = SimpleNamespace(state=SimpleNamespace(cards={"card-id": card}))
        cases = (
            ({"_source_ref": "card-ref"}, ("card-id", "card-ref")),
            ({"_source_object_id": "card-id"}, ("card-id", "card-ref")),
            ({"_source_ref": "departed-ref"}, ("", "departed-ref")),
            ({"_source_object_id": "departed-id"}, ("departed-id", "")),
        )
        for reader in self.readers:
            for effect, expected in cases:
                with self.subTest(effect=effect):
                    self.assertEqual(reader(effect, context), expected)


if __name__ == "__main__":
    unittest.main()
