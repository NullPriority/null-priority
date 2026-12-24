import unittest
from unittest.mock import Mock, patch

from inherited_composition_fixture import InheritedNativeFixture
from tests import test_impl241_02 as entry
from quorune.block_transition_engine_adapter import dispatch_count_changes
from quorune.block_transitions import BlockTransitionError
from quorune.declaration_costs import DeclarationCost
from quorune.errors import GameRuleError
from quorune.rules.opponent_block_control import issue_block_payment


class CombatTests(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def test_atomic_counts(self):
        attacker = self.token("A", attacking="B")
        blocker = self.token("B")
        self.put(attacker, blocker)
        previous = Mock()
        previous.total.side_effect = lambda oid: False if oid == max(
            attacker.object_id, blocker.object_id) else 0
        with patch.object(self.engine, "_dispatch_semantic_event") as dispatch:
            with self.assertRaises(BlockTransitionError):
                dispatch_count_changes(self.engine, previous)
            dispatch.assert_not_called()
            previous.total.side_effect = None
            previous.total.return_value = 0
            dispatch_count_changes(self.engine, previous)
            self.assertEqual(2, dispatch.call_count)
            dispatch.reset_mock()
            self.assertEqual((), self.put(attacker, blocker))
            dispatch.assert_not_called()

    def test_issue(self):
        host = Mock()
        def offer(*costs):
            issue_block_payment(host, defender="B", chooser="A", blocks={"x": ["y"]},
                                requirements={"W": len(costs)}, selected_costs=costs)
        cost = DeclarationCost("tax", "x", "y", "B", (("W", 1),))
        with self.assertRaises(GameRuleError):
            offer(cost, cost)
        with self.assertRaises(GameRuleError):
            offer(DeclarationCost("tax", "x", "y", "C", (("W", 1),)))
        host.permissions.issue.assert_not_called()
        offer(cost)
        host.permissions.issue.assert_called_once()
