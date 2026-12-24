"""Behavior contracts for shared semantic adapters."""
from __future__ import annotations

from collections import UserDict
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.replacement.immutable import FrozenMap, ImmutableValueError
from quorune.semantic_choices import model
from quorune.semantic_runtime.damage_removal_draconic_riddle_runtime import (
    _ensure_stats_list as ensure_draconic_stats_list,
)
from quorune.semantic_runtime.semantic_runtime_helpers_01 import shared_ensure_stats_list_1e099dcd
from quorune.semantic_runtime.semantic_runtime_helpers_02 import shared_ensure_stats_list_f601924e
from quorune.semantic_runtime.semantic_runtime_helpers_03 import shared_bind_actor_source_fields


class LegacyStatsListContractTests(unittest.TestCase):
    def test_falsey_list_subclass_remains_the_same_live_bucket(self):
        class FalsyList(list):
            def __bool__(self):
                return False

        class Stats(dict):
            def get(self, key):
                calls.append(("get", key))
                return super().get(key)

            def __setitem__(self, key, value):
                raise AssertionError("existing list must stay in place")

        calls = []
        bucket = FalsyList([object()])
        stats = Stats(history=bucket)
        player = SimpleNamespace(stats=stats)
        self.assertIs(shared_ensure_stats_list_1e099dcd(pstate=player, key="history"), bucket)
        self.assertIs(shared_ensure_stats_list_f601924e(player_state=player, key="history"), bucket)
        self.assertIs(ensure_draconic_stats_list(pstate=player, key="history"), bucket)
        self.assertIs(player.stats, stats)
        self.assertEqual(calls, [("get", "history")] * 3)

    def test_invalid_outer_mapping_is_replaced_before_key_validation(self):
        original = UserDict(history=[1])
        player = SimpleNamespace(stats=original)
        with self.assertRaises(TypeError):
            ensure_draconic_stats_list(pstate=player, key=[])
        self.assertEqual(player.stats, {})
        self.assertIs(type(player.stats), dict)
        self.assertEqual(original, {"history": [1]})

    def test_bucket_assignment_failure_propagates_after_the_read(self):
        class RejectingStats(dict):
            def get(self, key):
                calls.append(("get", key))
                return super().get(key)

            def __setitem__(self, key, value):
                calls.append(("set", key, value))
                raise error

        calls = []
        error = RuntimeError("bucket assignment rejected")
        stats = RejectingStats(history=False, other=7)
        player = SimpleNamespace(stats=stats)
        with self.assertRaises(RuntimeError) as observed:
            shared_ensure_stats_list_1e099dcd(pstate=player, key="history")
        self.assertIs(observed.exception, error)
        self.assertEqual(calls, [("get", "history"), ("set", "history", [])])
        self.assertEqual(stats, {"history": False, "other": 7})


class ChoiceContextConstructionTests(unittest.TestCase):
    def test_capability_context_keeps_canonical_order_and_uncoerced_values(self):
        result = model.capability_choice_context("Card", None, 0, "")
        self.assertIs(type(result), FrozenMap)
        self.assertEqual(tuple(result), ("capability", "card_name", "controller", "source_ref"))
        self.assertEqual(dict(result), {
            "card_name": "Card", "capability": None, "controller": 0, "source_ref": "",
        })

    def test_legal_references_are_snapshotted_and_ordered(self):
        refs = ["A3", "A1", "A3"]
        result = model.legal_refs_choice_context("Card", "source@2", "A", refs)
        refs.append("A9")
        self.assertEqual(tuple(result), ("card_name", "controller", "legal_refs", "source_ref"))
        self.assertEqual(result["legal_refs"], ("A3", "A1", "A3"))
        self.assertEqual(result["source_ref"], "source@2")
        self.assertEqual(result["controller"], "A")

    def test_context_values_are_independent_immutable_snapshots(self):
        card_name = {"localized": ["Card"]}
        first = model.capability_choice_context(card_name, "capability", "A", "source")
        second = model.capability_choice_context(card_name, "capability", "A", "source")
        card_name["localized"].append("Changed")
        self.assertIsNot(first, second)
        self.assertEqual(first, second)
        self.assertEqual(first["card_name"]["localized"], ("Card",))
        with self.assertRaises(TypeError):
            first["controller"] = "B"

    def test_unsupported_values_keep_original_freezing_failure(self):
        value = object()
        with self.assertRaises(ImmutableValueError) as expected:
            FrozenMap({"card_name": "Card", "capability": value, "controller": "A", "source_ref": "s"})
        with self.assertRaises(ImmutableValueError) as observed:
            model.capability_choice_context("Card", value, "A", "s")
        self.assertEqual(str(observed.exception), str(expected.exception))

    def test_source_expressions_finish_in_order_before_freezing(self):
        events = []

        class Values:
            def __getattr__(self, name):
                events.append(name)
                return name

        def freeze(payload):
            events.append(("freeze", tuple(payload.items())))
            return payload

        values = Values()
        with patch.object(model, "FrozenMap", freeze):
            result = model.capability_choice_context(
                values.card_name, values.capability, values.controller, values.source_ref,
            )
        self.assertEqual(events[:4], ["card_name", "capability", "controller", "source_ref"])
        self.assertEqual(events[4], ("freeze", tuple(result.items())))

    def test_legal_reference_context_preserves_frozen_value_identity(self):
        refs = FrozenMap({"A1": "incarnation@4"})
        result = model.legal_refs_choice_context("Card", "source", "A", refs)
        self.assertIs(result["legal_refs"], refs)


class ChoiceSourceBindingTests(unittest.TestCase):
    def test_effect_values_take_precedence_without_reading_item(self):
        class NoFallback:
            def __getattribute__(self, name):
                raise AssertionError(name)

        self.assertEqual(
            model.choice_source_binding({"controller": "B", "source_ref": "explicit"}, NoFallback()),
            ("B", "explicit"),
        )

    def test_falsey_effect_values_use_item_then_empty_string(self):
        item = SimpleNamespace(controller="A", ref="source@2")
        self.assertEqual(model.choice_source_binding({"controller": 0, "source_ref": False}, item),
                         ("A", "source@2"))
        self.assertEqual(model.choice_source_binding({}, SimpleNamespace()), ("", ""))

    def test_controller_coercion_finishes_before_source_fallback(self):
        item = SimpleNamespace(controller="A", ref="before")

        class Controller:
            def __str__(self):
                item.ref = "after"
                return "B"

        self.assertEqual(model.choice_source_binding({"controller": Controller()}, item), ("B", "after"))

    def test_get_is_called_with_one_argument_in_order(self):
        reads = []

        class Payload:
            def get(self, key):
                reads.append(key)
                return 1 if key == "controller" else 2

        self.assertEqual(model.choice_source_binding(Payload(), None), ("1", "2"))
        self.assertEqual(reads, ["controller", "source_ref"])

    def test_controller_failure_does_not_read_source(self):
        reads = []

        class Payload:
            def get(self, key):
                reads.append(key)
                raise ValueError("controller unavailable")

        with self.assertRaisesRegex(ValueError, "controller unavailable"):
            model.choice_source_binding(Payload(), None)
        self.assertEqual(reads, ["controller"])


class ChoiceVersionGuardTests(unittest.TestCase):
    def test_version_guard_retains_numeric_equality_policy(self):
        for version in (1, True, 1.0):
            with self.subTest(version=version):
                self.assertIsNone(model.require_choice_version({"v": version}, "v", "invalid"))

    def test_version_guard_keeps_exact_error_text(self):
        for version in (None, 0, 2, "1"):
            with self.subTest(version=version):
                with self.assertRaises(model.SemanticChoiceError) as raised:
                    model.require_choice_version({"v": version}, "v", "Card continuation is invalid")
                self.assertEqual(str(raised.exception), "Card continuation is invalid")

    def test_version_guard_uses_one_argument_get_once(self):
        reads = []

        class Payload:
            def get(self, key):
                reads.append(key)
                return 1

        model.require_choice_version(Payload(), "version-key", "invalid")
        self.assertEqual(reads, ["version-key"])

    def test_reader_failure_is_not_replaced_by_semantic_error(self):
        class Payload:
            def get(self, key):
                raise RuntimeError("unreadable version")

        with self.assertRaisesRegex(RuntimeError, "unreadable version"):
            model.require_choice_version(Payload(), "v", "invalid")


class RuntimeSourceBindingTests(unittest.TestCase):
    def test_explicit_actor_and_source_keep_the_payload_and_avoid_item_reads(self):
        class NoFallback:
            def __getattribute__(self, name):
                raise AssertionError(name)

        original = {"_actor": "B", "_source_ref": "explicit", "payload": [1]}
        bound, actor, source = shared_bind_actor_source_fields(None, NoFallback(), original)
        self.assertEqual((actor, source), ("B", "explicit"))
        self.assertEqual(bound, original)
        self.assertIsNot(bound, original)
        self.assertIs(bound["payload"], original["payload"])

    def test_source_object_lookup_precedes_card_object_fallback(self):
        host = SimpleNamespace(cards={"primary": SimpleNamespace(ref="source@1")})
        item = SimpleNamespace(controller="A", source_object_id="primary", card_object_id="secondary")
        bound, actor, source = shared_bind_actor_source_fields(host, item, {"op": "choice"})
        self.assertEqual((actor, source), ("A", "source@1"))
        self.assertEqual(bound, {"op": "choice", "_actor": "A", "_source_ref": "source@1"})

    def test_falsey_source_object_id_uses_card_object_id(self):
        host = SimpleNamespace(cards={"fallback": SimpleNamespace(ref="source@2")})
        item = SimpleNamespace(controller="A", source_object_id="", card_object_id="fallback")
        self.assertEqual(shared_bind_actor_source_fields(host, item, {})[2], "source@2")

    def test_missing_primary_object_does_not_rebind_to_secondary_object(self):
        host = SimpleNamespace(cards={"secondary": SimpleNamespace(ref="wrong-source")})
        item = SimpleNamespace(controller="A", source_object_id="missing", card_object_id="secondary")
        self.assertEqual(shared_bind_actor_source_fields(host, item, {})[2], "")

    def test_missing_source_and_actor_remain_empty(self):
        bound, actor, source = shared_bind_actor_source_fields(SimpleNamespace(cards={}), SimpleNamespace(), {})
        self.assertEqual((bound, actor, source), ({"_actor": "", "_source_ref": ""}, "", ""))

    def test_copy_finishes_before_controller_fallback(self):
        events = []

        class Payload:
            def keys(self):
                events.append("keys")
                return ["extra"]

            def __getitem__(self, key):
                events.append(key)
                return 3

        class Item:
            @property
            def controller(self):
                events.append("controller")
                return "A"

        bound, actor, source = shared_bind_actor_source_fields(None, Item(), Payload())
        self.assertEqual(events, ["keys", "extra", "controller"])
        self.assertEqual((bound["extra"], actor, source), (3, "A", ""))


if __name__ == "__main__":
    unittest.main()
