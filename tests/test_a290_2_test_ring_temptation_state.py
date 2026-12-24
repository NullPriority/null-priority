from __future__ import annotations

import unittest
from tests.test_ring_temptation_state import (
    RingBearerChoicePlan,
    RingOwnerHost,
    RingStateError,
    current_ring_state,
    json,
    prepare_ring_temptation,
)


class RingTemptationStateOwnerTests(unittest.TestCase):
    def test_restored_bearer_plan_rejects_each_identity_collision(self):
        host = RingOwnerHost()
        host.add_creature('C1')
        host.add_creature('C2')
        plan = prepare_ring_temptation(host, player='A', reason='identity')
        first = plan.candidates[0]
        for field in ('object_id', 'object_ref', 'logical_object_id'):
            for origin in (first.identity, plan.state.emblem):
                with self.subTest(field=field, origin=origin.object_ref):
                    payload = plan.to_dict()
                    payload['candidates'][1]['identity'][field] = getattr(origin, field)
                    with self.assertRaises(RingStateError):
                        RingBearerChoicePlan.from_dict(payload)
        self.assertEqual(plan, RingBearerChoicePlan.from_dict(plan.to_dict()))

    def test_reselection_and_impossible_choice_dispatch_once_after_commit(self):
        from quorune.ring_state import pending_ring_choice_plan
        from quorune.semantic_runtime.ring_execution import execute_ring_intent
        from quorune.semantic_runtime.ring_intent import BeginRingTemptationIntent, CompleteRingBearerIntent

        host = RingOwnerHost()
        borrowed = host.add_creature('C1', owner='B')
        other = host.add_creature('C2')
        foreign = host.add_creature('C3', owner='B', controller='B')
        events = []
        host._dispatch_semantic_event = lambda event, details: events.append((event, details))
        for count, chosen in enumerate((borrowed, borrowed, other, None), 1):
            if chosen is None:
                host.types[borrowed.object_id] = host.types[other.object_id] = 'Artifact'
            execute_ring_intent(host, BeginRingTemptationIntent('A', 'witness'))
            plan = pending_ring_choice_plan(host, 'A')
            self.assertEqual(1, len(host.state.players['A'].zones['command']))
            self.assertEqual(count, plan.state.ability_level)
            self.assertEqual(count - 1, len(events))
            restored = RingBearerChoicePlan.from_dict(json.loads(json.dumps(plan.to_dict())))
            before = host.checkpoint()
            with self.assertRaises(RingStateError):
                execute_ring_intent(host, CompleteRingBearerIntent(restored, foreign.ref, 'witness'))
            self.assertEqual(before, host.checkpoint())
            self.assertEqual(count - 1, len(events))
            selected = chosen.ref if chosen else None
            execute_ring_intent(host, CompleteRingBearerIntent(restored, selected, 'witness'))
            self.assertEqual(count, len(events))
            event, facts = events[-1]
            self.assertEqual(('player.ring_tempted', 'A', count, chosen is not None, selected),
                             (event, facts['player'], facts['temptation_count'],
                              facts['creature_chosen'], facts['chosen_bearer']))
            bearer = chosen or other
            self.assertEqual(bearer.ref, facts['ring_bearer'])
            self.assertEqual(bearer.object_id, current_ring_state(host, 'A').bearer.identity.object_id)
            self.assertIsNone(current_ring_state(host, 'B'))
