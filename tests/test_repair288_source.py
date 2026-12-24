from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.object_query import contextual_you, ObjectQueryError
from quorune.semantic_runtime.intents import CounterStackIntent
from quorune.semantic_runtime.stack_execution import execute_stack_counter
from quorune.target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding
from quorune.trigger_batches import PendingTriggerItem
from quorune.trigger_processing import place_trigger_items
from tests import test_impl247_18 as counters
from tests import test_opponent_keyword_prohibition as denial
from tests.test_trigger_targeting import _Host


class SourceTests(TestCase):
    def test_repair288_source_SourceTests_placement(self):
        host = _Host([], {})
        host.state.cards["recipient"] = SimpleNamespace(logical_object_id="new", ref="private")
        binding = TargetingSourceBinding("recipient", "R", "old", "battlefield", "B", "Creature", ())
        item = StackItem("trigger", "S1", "triggered_ability", "B", "Granted",
                         source_object_id="recipient", context={TARGETING_SOURCE_CONTEXT: binding.to_dict()})
        saved = PendingTriggerItem.from_dict(item.to_dict())
        bad = deepcopy(item)
        bad.ref = "S2"
        bad.source_object_id = "donor"
        with self.assertRaises(GameRuleError):
            place_trigger_items(host, [saved, bad.to_dict()])
        self.assertEqual((host.state.stack, host.logs), ([], []))
        place_trigger_items(host, [saved])
        placed, = host.state.stack
        self.assertEqual(placed.context["source_logical_object_id"], "old")
        self.assertIsNone(host.logs[0][0][3]["source"])
        for occurrence in (saved, placed):
            self.assertEqual(contextual_you(occurrence), "B")
            with self.assertRaises(ObjectQueryError):
                contextual_you(occurrence, attempting_player="A")

    def test_repair288_source_SourceTests_mana(self):
        from quorune.all_player_turn_rule_model import ResolvedTurnLandManaTrigger, TurnLandManaTriggerSpec
        from quorune.triggered_mana import resolved_turn_mana_providers

        for seat in ("B", None):
            rule = ResolvedTurnLandManaTrigger("E1", "S1", 1, TurnLandManaTriggerSpec("forest", "G"),
                                               controller=seat)
            state = SimpleNamespace(continuous_effects=[type(rule).from_dict(rule.to_dict())])
            provider, = resolved_turn_mana_providers(SimpleNamespace(state=state))
            result = provider.options({"G": 1})[0]
            with self.assertRaises(ObjectQueryError):
                contextual_you(result, attempting_player="A")
            if seat:
                self.assertEqual(contextual_you(result), seat)
            else:
                with self.assertRaises(ObjectQueryError):
                    contextual_you(result)

    def engine(self):
        fixture = denial.OpponentKeywordProhibitionRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        return fixture().session(288113).engine

    def test_repair288_source_SourceTests_dispatch(self):
        engine = self.engine()
        ctx = counters.CounterTests()
        ctx.setUp()
        engine.state.stack.extend(ctx.host.state.stack)
        intent = CounterStackIntent("A", "S2", "counter", "A")
        before = deepcopy(engine.state.stack)
        execute_stack_counter(engine, intent)
        self.assertEqual(engine.state.stack, before)
        ctx.target.context.pop("cant_be_countered")
        ctx.parent.context["target_schema_override"] = {"categories": ["spell"]}
        with self.assertRaises(GameRuleError):
            execute_stack_counter(engine, intent)
        self.assertEqual(len(engine.state.stack), 3)
        ctx.parent.context["target_schema_override"]["categories"] = ["ability"]
        remaining = deepcopy([engine.state.stack[0], ctx.parent])
        execute_stack_counter(engine, intent)
        self.assertEqual(engine.state.stack, remaining)

    def test_expiry(self):
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects

        engine = self.engine()
        add = denial.OpponentKeywordProhibitionRuntimeTests().add
        source = add(engine, "Archetype of Imagination", ref="deny")
        target = add(engine, "Generic Bound Body", seat="B", ref="body")
        target.counters["flying"] = 1
        denial.create_resolution_continuous_effect_components(
            engine, source=denial.ResolutionEffectSource(stack_ref="S-grant"), targets=(target,),
            components=(
                denial.ResolutionContinuousComponent(denial.Layer.ABILITY, "6", (
                    denial.ContinuousOperation("add_ability", "Flying"),
                    denial.ContinuousOperation("add_ability", "Haste"))),
                denial.ResolutionContinuousComponent(denial.Layer.POWER_TOUGHNESS, "7c", (
                    denial.ContinuousOperation("modify_power_toughness", (2, 2)),)),
            ))
        self.assertEqual(engine._numeric_stat(target.object_id, "power"), 4)
        self.assertIn("haste", engine._combat_keywords(target))
        self.assertNotIn("flying", engine._combat_keywords(target))
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(engine._numeric_stat(target.object_id, "power"), 2)
        self.assertNotIn("haste", engine._combat_keywords(target))
        self.assertNotIn("flying", engine._combat_keywords(target))
        engine.move_card(source.object_id, "graveyard", log=False)
        self.assertIn("flying", engine._combat_keywords(target))

    def test_repair288_source_SourceTests_control(self):
        from tests.test_object_domains import card, facts, CardInstance, query_objects, ObjectQuerySpec

        value = card("stolen", "battlefield")
        value.controller = "B"
        for zone, seat in (("battlefield", "B"), ("stack", "B"), ("graveyard", None)):
            value.zone = zone
            value.zone_change_counter += 1
            restored = CardInstance.from_dict(value.to_dict())
            row = facts(restored)
            self.assertEqual(row.controller, seat)
            self.assertEqual(contextual_you(row), seat or "A")
            self.assertEqual(contextual_you(restored, attempting_player="C"), "C")
            self.assertEqual(query_objects((row,), ObjectQuerySpec(zones=(zone,))), (row,))
            self.assertEqual(row.controller, seat)
