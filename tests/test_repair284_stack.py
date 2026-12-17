import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError, StateInvariantError
from quorune.model import StackItem
from quorune.stack_resolution import live_resolution_item, _preview_ability_resolution_ordinal, _finish_craft_return
from quorune.stack_counter import counter_stack_item


class Stack(unittest.TestCase):
    def setUp(self):
        self.item = StackItem("id", "S1", "triggered_ability", "B", "trigger")
        self.host = NS(state=NS(stack=[self.item], cards={}, active_player="A"))

    def test_repair284_stack_Stack_batch(self):
        from quorune.selection.storm import StormCompletionContext, StormTargetChoiceOwnerMixin

        commit = StormTargetChoiceOwnerMixin._commit_storm_copies
        ctx = StormCompletionContext("B", {}, self.item, 2, {})
        rows = [StackItem("id"+i, "S"+i, "spell_copy", "B", "copy") for i in ("3", "2")]
        host = self.host
        host._create_copy_object = Mock(side_effect=[NS(object_id="c"), NS(object_id="d")])
        host._log = host._grant_priority = Mock()
        rows[1].controller = "A"
        with self.assertRaises(GameRuleError):
            commit(host, ctx, rows)
        host._create_copy_object.assert_not_called()
        rows[1].controller = "B"
        commit(host, ctx, rows)
        self.assertEqual(["S3", "S2"], [row.ref for row in host.state.stack])

    def test_repair284_stack_Stack_parent(self):
        child = StackItem("other", "S2", "spell", "A", "child")
        self.host.state.stack.append(child)
        self.assertEqual("B", live_resolution_item(self.host, "S1").controller)
        child.stack_id = "id"
        with self.assertRaises(StateInvariantError):
            live_resolution_item(self.host, "S1")
        with self.assertRaises(GameRuleError):
            counter_stack_item(self.host, "S1")
        self.assertEqual([self.item, child], self.host.state.stack)

    def test_repair284_stack_Stack_ordinal(self):
        self.host.state.turn_sequence = 1
        self.host.state.turn_history = NS(schema_version=1, turn_sequence=1)
        self.host._current_turn_history = lambda kind: []
        self.item.semantic_key = "key"
        self.item.context.update(targets_revalidated=True, source_logical_object_id="c@1")
        self.assertEqual(1, _preview_ability_resolution_ordinal(self.host, self.item))
        self.item.context["pending_resolution_ordinal"][-1] = True
        with self.assertRaises(GameRuleError):
            _preview_ability_resolution_ordinal(self.host, self.item)

    def test_repair284_stack_Stack_craft(self):
        self.item.kind = "activated_ability"
        self.item.source_object_id = "c"
        self.item.context.update(resolving_craft=1, craft_exile_identity="c@1", craft_materials=[])
        with self.assertRaises(GameRuleError):
            _finish_craft_return(self.host, self.item)
        self.item.context["resolving_craft"] = True
        _finish_craft_return(self.host, self.item)
        self.assertNotIn("resolving_craft", self.item.context)

    def test_repair284_stack_Stack_damage(self):
        from quorune.rules import announced_damage_draw as rule
        from quorune.semantic_runtime.stack_instruction_preparation import _prepare_source_bound_effect
        from quorune.semantic_runtime.context import SemanticNodeError

        self.item.semantic_key = "spell"
        effects = rule.effects()
        self.host.semantics = {"spell": NS(effects=effects, capability_dependencies=(rule.CAPABILITY,))}
        with patch.object(rule, "bind", return_value=None) as bind:
            with self.assertRaises(SemanticNodeError):
                _prepare_source_bound_effect(self.host, self.item, effects[0], 1)
            bind.assert_not_called()
            self.assertEqual((True, None), _prepare_source_bound_effect(self.host, self.item, effects[1], 1))
