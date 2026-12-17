import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.mandatory_loop_model import (
    LINKED_EXILE_LOOP_FAMILY, LoopTrace, MandatoryLinkedLoopWatch,
)
from quorune.model import StackItem
from quorune.selection.copy_targets import stack_copy_context
from quorune.stack_counter import (
    CounteredAbilityActivationLock, counter_ability_with_activation_lock,
    counter_ability_with_source_loss,
)
from tests.test_trigger_targeting import _Host, _item
from quorune.trigger_targeting import begin_pending_trigger_target_selection


class CounterTests(unittest.TestCase):
    def setUp(self):
        original = StackItem("one", "S1", "triggered_ability", "B", "Private label",
                             context={"cant_be_countered": True})
        context = stack_copy_context(original, {}, {}, permanent_spell=False, characteristics={})
        self.target = StackItem("two", "S2", original.kind, "C", "Copy", context=context)
        original.context.clear()
        self.parent = StackItem("three", "S3", "spell_copy", "A", "Counter copy",
                                targets=["S2"], context={"currently_resolving": True})
        self.host = _Host([original, self.target, self.parent], {})
        self.source = SimpleNamespace(stack_ref="S3", object_id=None)

    def attempt(self, mode=CounteredAbilityActivationLock.AFTER_SUCCESS):
        counter_ability_with_activation_lock(
            self.host, "S2", source=self.source, actor="A", reason="test", mode=mode,
        )

    def test_protected_copy_keeps_own_restriction(self):
        before = deepcopy(self.host.state.stack)
        self.attempt()
        self.parent.kind = "triggered_ability"
        counter_ability_with_source_loss(
            self.host, "S2", source=self.source, actor="A", reason="test",
        )
        self.parent.kind = "spell_copy"
        self.assertEqual(before, self.host.state.stack)
        self.assertEqual(["stack.counter.failed"] * 2, [args[1] for args, _ in self.host.logs])
        for args, _ in self.host.logs:
            self.assertEqual("S2", args[3]["stack"])
            self.assertNotIn("Private label", str(args))

    def test_attempt_lock_preserves_source_identity(self):
        self.target.kind = "activated_ability"
        self.target.source_object_id = "permanent"
        self.target.context["source_logical_object_id"] = "before"
        card = SimpleNamespace(object_id="permanent", logical_object_id="before",
                               phased_out=False, zone="battlefield")
        self.host.state.cards[card.object_id] = card
        with patch("quorune.continuous_effect_state.commit_resolved_activation_prohibition") as commit:
            self.attempt()
            commit.assert_not_called()
            self.attempt(CounteredAbilityActivationLock.AFTER_ATTEMPT)
            commit.assert_called_once()
            card.logical_object_id = "after"
            self.attempt(CounteredAbilityActivationLock.AFTER_ATTEMPT)
            commit.assert_called_once()
        self.assertIs(self.target, self.host.state.stack[1])

    def test_invalid_binding_fails_before_attempt(self):
        with self.assertRaises(GameRuleError):
            self.attempt(CounteredAbilityActivationLock.AFTER_ATTEMPT)
        with self.assertRaises(GameRuleError):
            self.attempt("counter_attempt")
        self.parent.targets = ["S1"]
        with self.assertRaises(GameRuleError):
            self.attempt()
        self.parent.targets = ["S2"]
        self.host.state.stack[0].stack_id = "S2"
        with self.assertRaises(GameRuleError):
            self.attempt()
        self.assertFalse(self.host.logs)
        self.assertEqual(3, len(self.host.state.stack))


class WitnessTests(unittest.TestCase):
    def test_invalid_closing_edges_never_draw(self):
        watch, _ = MandatoryLinkedLoopWatch(schema_version=2).observe("a" * 64, "S1")
        for cursor, order in (("", "AB"), (None, "AB"), ("S2", "ABA"), ("S2", "")):
            with self.assertRaises(ValueError):
                watch.observe_trace("a" * 64, cursor, family=LINKED_EXILE_LOOP_FAMILY,
                                    trace=LoopTrace(), turn_order=order, active_player="A")
        self.assertEqual("S1", watch.cursor)

    def test_multiplayer_replay_with_unless(self):
        watch, _ = MandatoryLinkedLoopWatch(schema_version=2).observe("b" * 64, "S1")
        for chosen, expected in ((True, None), (False, "D")):
            trace = LoopTrace(("B", "D"), (("C", chosen),))
            replay = MandatoryLinkedLoopWatch.from_dict(watch.to_dict())
            cleared, decision = replay.observe_trace(
                "b" * 64, "S2", family=LINKED_EXILE_LOOP_FAMILY,
                trace=LoopTrace.from_dict(trace.to_dict()), turn_order="ABCD", active_player="C",
            )
            self.assertFalse(decision.draw)
            self.assertEqual(expected, decision.diverging_seat)
            self.assertEqual(watch.cleared(), cleared)


class TriggerTests(unittest.TestCase):
    def begin(self, host):
        return begin_pending_trigger_target_selection(
            host, decision_role="pilot", log_reason_field="reason",
        )

    def test_duplicate_prompt_reference_fails_before_issue(self):
        first, other = _item("S1", "legal"), _item("S1", "legal")
        other.controller = "D"
        host = _Host([first, other], {"legal": {"legal_refs": ["A"], "count": 1}})
        before = deepcopy(host.state.stack)
        with self.assertRaises(GameRuleError):
            self.begin(host)
        self.assertFalse(host.permissions.issued)
        self.assertEqual(before, host.state.stack)
        self.assertFalse(host.logs)

    def test_illegal_trigger_clears_proof_even_if_uncounterable(self):
        item = _item("S1", "missing")
        item.context["cant_be_countered"] = True
        host = _Host([item], {})
        initial = MandatoryLinkedLoopWatch(schema_version=2)
        host.state.mandatory_linked_loop, _ = initial.observe("a" * 64, "S0")
        self.assertFalse(self.begin(host))
        self.assertEqual(initial, host.state.mandatory_linked_loop)
        self.assertEqual([], host.state.stack)
        self.assertEqual("stack.trigger.removed", host.logs[0][0][1])
        self.assertEqual("no_legal_targets", host.logs[0][0][3]["reason"])
        self.assertFalse(host.permissions.issued)
