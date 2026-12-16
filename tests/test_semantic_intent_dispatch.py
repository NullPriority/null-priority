from __future__ import annotations

import unittest
from unittest.mock import patch

from quorune.semantic_runtime import executor
from quorune.semantic_runtime.intents import AddManaIntent, IntentPlan


class SemanticIntentDispatchTests(unittest.TestCase):
    @unittest.skipIf(executor._quorune_rules_native is None, "Rust extension is optional")
    def test_intent_plan_keeps_effect_order_and_routes_unregistered_subclasses(self):
        class LegacyManaIntent(AddManaIntent):
            pass

        class Sink:
            def apply_mana_intent(self, intent):
                calls.append((intent.player, intent.amount))
                return intent.amount

        calls = []
        plan = IntentPlan("mana", "synthetic", (
            AddManaIntent("A", "C", 1, "A", "synthetic"),
            LegacyManaIntent("B", "C", 2, "B", "synthetic"),
            AddManaIntent("A", "C", 3, "A", "synthetic"),
        ), result_shape="by_player")
        native = executor._quorune_rules_native
        with (
            patch.object(native, "dispatch_semantic_intent", wraps=native.dispatch_semantic_intent) as dispatch,
            patch.object(executor, "_synchronize_instruction_observers",
                         side_effect=lambda sink: calls.append(("observed",))),
        ):
            self.assertEqual({"A": 3, "B": 2}, executor.execute_intent_plan(Sink(), plan))
        self.assertEqual([("A", 1), ("B", 2), ("A", 3), ("observed",)], calls)
        self.assertEqual(2, dispatch.call_count)

    def test_counter_batch_routes_preserve_typed_owners_and_result_keys(self):
        cleanup = executor.FateCleanup("A", "stone", "sweep")
        travel = executor.TimeTravelIntent("B", "clock", (("card", "card@1", 2),), ("add",))
        calls = []

        class Sink:
            def remove_all_counters_intent(self, intent):
                calls.append(("cleanup", intent))
                return "removed"

            def time_travel_intent(self, intent):
                calls.append(("travel", intent))
                return "added"

        plan = IntentPlan("counters", "synthetic", (cleanup, travel), result_shape="by_player")
        expected = {"counters": "removed", "B": "added"}
        with patch.object(executor, "_synchronize_instruction_observers"):
            self.assertEqual(expected, executor.execute_intent_plan(Sink(), plan))
        self.assertEqual([("cleanup", cleanup), ("travel", travel)], calls)
        calls.clear()
        with patch.object(executor, "_PREPARED_INTENT_ROUTES", {}), patch.object(
            executor, "_synchronize_instruction_observers"
        ):
            self.assertEqual(expected, executor.execute_intent_plan(Sink(), plan))
        self.assertEqual([("cleanup", cleanup), ("travel", travel)], calls)

    def test_draw_rejection_precedes_every_intent_commit(self):
        from quorune.semantic_runtime.intents import DrawCardsIntent

        with patch.object(executor, "_execute_single_intent") as commit:
            plan = IntentPlan("draw", "synthetic", (
                AddManaIntent("A", "C", 1, "A", "synthetic"),
                DrawCardsIntent("A", 1, "synthetic"),
            ), result_shape="by_player")
            with self.assertRaisesRegex(executor.SemanticNodeError, "replacement-aware draw coordinator"):
                executor.execute_intent_plan(object(), plan)
        commit.assert_not_called()

    @unittest.skipIf(executor._quorune_rules_native is None, "Rust extension is optional")
    def test_generated_route_resolves_the_current_effect_owner_each_time(self):
        from quorune.rules import city_blessing

        sink = object()
        plan = IntentPlan("ascend", "synthetic", (executor.AscendIntent("A", "synthetic"),))
        native = executor._quorune_rules_native
        with (
            patch.object(native, "dispatch_semantic_intent", wraps=native.dispatch_semantic_intent) as dispatch,
            patch.object(executor, "_synchronize_instruction_observers"),
        ):
            for result in (True, False):
                with patch.object(city_blessing, "award_citys_blessing", return_value=result) as award:
                    self.assertIs(result, executor.execute_intent_plan(sink, plan))
                    award.assert_called_once_with(sink, "A", reason="synthetic")
        self.assertEqual(2, dispatch.call_count)
