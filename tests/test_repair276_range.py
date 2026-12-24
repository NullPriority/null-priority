from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.rules.influence import influence_at_turn_start
from quorune.trigger_targeting import _observe_mandatory_position


class RangeTests(TestCase):
    def test_loop_commits_ordered_draw_through_roster(self):
        seats = tuple("abcd")
        for radius, expected in ((None, seats), (1, ("a", "c"))):
            trace = Mock(cursor=None)
            trace.observe_trace.return_value = (trace, NS(draw=True))
            state = NS(turn_order=seats, active_player="a", mandatory_linked_loop=trace,
                       influence_snapshot=influence_at_turn_start(seats, radius))
            host = NS(state=state)
            roster = NS(active=seats)
            controllers = Mock(return_value=("c", "a"))
            with patch("quorune.state_based_execution.OutcomeRoster.current", return_value=roster), \
                    patch("quorune.state_based_execution.commit_effect_outcomes") as commit:
                self.assertTrue(_observe_mandatory_position(
                    host, (), 1, family="loop", reason="loop", controllers=controllers,
                ))
                commit.assert_called_once_with(host, roster, reason="loop", draw_controllers=expected)
                self.assertEqual(controllers.call_count, int(radius is not None))

    def test_block_observer_role_and_pair(self):
        from quorune.block_transition_engine_adapter import _dispatch_attacker_becomes_blocked
        from quorune.rules.influence import trigger_observers

        sources = tuple(NS(controller=s) for s in "abcde")
        state = NS(influence_snapshot=influence_at_turn_start(tuple("abcde"), 1),
                   combat=NS(attackers={"id": "c"}), players=dict.fromkeys("abcde"))
        host = NS(state=state, active_seats=tuple("abcd"),
                  _defending_player_for_attacker=Mock(return_value="c"),
                  _dispatch_semantic_event=Mock(return_value=[]))
        attacker = NS(controller="b", reference="ref", keywords=(), object_id="id")
        event = NS(transition_id="event", to_dict=lambda: {})
        _dispatch_attacker_becomes_blocked(host, event, attacker, sources, [])
        self.assertEqual(host._dispatch_semantic_event.call_args.kwargs["sources"], sources[:3])
        self.assertEqual(trigger_observers(host, sources, "b", "c"), sources[1:3])

    def test_prior_controller_frozen_ring(self):
        from quorune.rules.influence import InfluenceError, trigger_observers

        state = NS(influence_snapshot=influence_at_turn_start(tuple("abcde"), 1))
        host = NS(state=state, active_seats=tuple("acde"))
        observers = (NS(controller="a"), NS(controller="b"))
        self.assertEqual(trigger_observers(host, observers, "b"), observers[:1])
        self.assertEqual(trigger_observers(host, observers, "c"), ())
        with self.assertRaises(InfluenceError):
            trigger_observers(host, observers, "unknown")
        state.influence_snapshot = None
        self.assertEqual(trigger_observers(host, observers, "c"), observers[:1])

    def test_keyword_no_allocation_for_departed_or_distant(self):
        from quorune import block_transition_engine_adapter as adapter

        event = NS(participants=(NS(object_id="id", controller="c"),))
        host = NS(active_seats=tuple("abc"), _next_ref=Mock(),
                  state=NS(influence_snapshot=influence_at_turn_start(tuple("abcd"), 1)))
        occurrences = tuple(NS(controller=s, affected=NS(object_id="id")) for s in "ad")
        with patch.object(adapter, "derive_block_keyword_trigger_occurrences", return_value=occurrences), \
                patch.object(adapter, "_dispatch_block_relationship_triggers", return_value=[]), \
                patch("quorune.ring_triggers.ring_block_stack_items", return_value=[]):
            self.assertEqual(adapter._block_transition_trigger_items(host, event), ([], (), []))
        host._next_ref.assert_not_called()
