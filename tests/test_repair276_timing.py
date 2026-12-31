from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError, StateInvariantError
from quorune.stack_resolution import live_resolution_item, require_live_resolution_item, ResolutionCompleted
from quorune.semantic_choices import engine_coordination as coordination
from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution
from quorune.target_player_query_amount_model import target_player_creature_count_amount


class TimingTests(TestCase):
    def setUp(self):
        self.parent = NS(ref="parent", controller="B")
        self.stack = [self.parent, NS(ref="child", controller="A")]
        self.host = Mock(state=NS(stack=self.stack))

    def test_children_and_alias(self):
        self.assertIs(live_resolution_item(self.host, "parent"), self.parent)
        require_live_resolution_item(self.host, self.parent)
        alias = NS(ref="parent", controller="B")
        with self.assertRaises(StateInvariantError):
            require_live_resolution_item(self.host, alias)
        self.stack.append(alias)
        with self.assertRaises(StateInvariantError):
            live_resolution_item(self.host, "parent")

    def test_resume_before_private_query(self):
        frame = NS(controller="A")
        continuation = NS(stack_ref="parent", semantic_frame=frame)
        decision = NS(continuation={})
        mixin = coordination.SemanticChoiceCoordinationMixin
        self.host._validated_choice_parent = mixin._validated_choice_parent.__get__(self.host)
        resume = mixin._complete_registered_semantic_choice
        with patch.object(coordination, "default_semantic_choice_registry") as registry:
            registry.return_value.decode_continuation.return_value = (Mock(), continuation)
            with self.assertRaisesRegex(GameRuleError, "controller changed"):
                resume(self.host, decision)
            frame.controller = "B"
            self.stack.append(self.parent)
            with self.assertRaisesRegex(GameRuleError, "unique live"):
                resume(self.host, decision)
        self.host._semantic_choice_query.assert_not_called()
        self.host._validate_semantic_frame.assert_not_called()

    def test_partial_quantity(self):
        item = NS(context={"targets_revalidated": True}, targets=[None, "B"])
        raw = target_player_creature_count_amount().to_dict()
        effect = {"op": "draw", "quantity": raw}
        self.assertEqual(prepare_source_bound_resolution(self.host, item, effect, 0), (True, None))
        from quorune.semantic_runtime.stack_instruction_preparation import _lost_quantity_target
        self.assertFalse(_lost_quantity_target(item, {"quantity": dict(raw, target_ref="$target.1")}))
        self.assertFalse(_lost_quantity_target(item, {"quantity": 1}))

    def test_repair276_timing_TimingTests_completion_payload(self):
        event = ResolutionCompleted("parent", "spell_copy", "B")
        subscriptions = self.host.semantics.programs_for_event
        subscriptions.return_value = ()
        event.dispatch(self.host)
        self.host._dispatch_semantic_event.assert_not_called()
        subscriptions.return_value = ("observer",)
        event.dispatch(self.host)
        self.host._dispatch_semantic_event.assert_called_once_with(
            "stack.resolved", {"stack_ref": "parent", "stack_kind": "spell_copy", "player": "B"},
            sources=self.host._semantic_event_sources.return_value,
        )
