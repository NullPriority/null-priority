from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.compiler.counter_permission_templates import fixed_counter_prohibition
from quorune.counter_permission import CounterPermissionSnapshot, CounterProhibitionRule
from quorune.counter_state import CounterChange, CounterStateError, commit_counter_changes, plan_counter_changes
from quorune.rules.untap_permissions import untap_is_permitted


class StunRemovalPermissionTests(TestCase):
    def test_live_restriction_preserves_stun_only_and_invalidates_stale_payment(self):
        text = "Stun counters can't be removed from permanents your opponents control."
        spec = fixed_counter_prohibition(text, source_name="Source")
        self.assertEqual("opponent_removal", spec.relation)
        self.assertIsNone(fixed_counter_prohibition(text.replace("opponents", "allies"), source_name="Source"))
        card = SimpleNamespace(
            zone="battlefield", controller="A", counters={"stun": 2, "shield": 1}, tapped=True,
        )
        host = SimpleNamespace(state=SimpleNamespace(cards={"c": card}), _semantic_event_sources=lambda **kw: ())
        change = CounterChange("permanent", "c", "stun", -1)
        rules = CounterPermissionSnapshot((CounterProhibitionRule(spec, "s", "B"),))
        with patch("quorune.semantic_runtime.counter_permissions.collect_counter_permissions") as read:
            read.return_value = CounterPermissionSnapshot()
            stale = plan_counter_changes(host, (change,))
            read.return_value = rules
            self.assertFalse(untap_is_permitted(host, card))
            with self.assertRaises(CounterStateError):
                commit_counter_changes(host, stale)
            plan = plan_counter_changes(host, (
                change, CounterChange("permanent", "c", "shield", -1),
            ))
            self.assertEqual((0, -1), tuple(t.applied_delta for t in plan.transitions))
            commit_counter_changes(host, plan)
            self.assertEqual({"stun": 2}, card.counters)
            card.controller = "B"
            self.assertEqual(-1, plan_counter_changes(host, (change,)).transitions[0].applied_delta)
            card.controller = "A"
            read.return_value = CounterPermissionSnapshot()
            self.assertEqual(-1, plan_counter_changes(host, (change,)).transitions[0].applied_delta)
            read.assert_called_with(host, removal=True)
