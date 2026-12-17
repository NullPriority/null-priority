"""CR 122.6, 122.6a and 122.7 at the committed placement boundary."""

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from quorune.counter_placement import CounterPlacementResult
from quorune.counter_placement_events import (
    COUNTER_PLACEMENT_EVENT, COUNTER_TRANSITION_EVENT, SINGLE_COUNTER_EVENT,
    capture_counter_placement_occurrences, dispatch_counter_placement_occurrences,
)
from quorune.counter_transition_model import CommittedCounterTransition
from quorune.entry_counters import (
    EffectEntryCounter, IntrinsicEntryCounter, effect_entry_counter_effects, intrinsic_entry_counter_effects,
)
from quorune.rules.counter_threshold_reset import hour_threshold_condition, source_counter_ordinal_condition
from quorune.trigger_discovery import semantic_event_condition_matches


class CommittedPlacementTests(unittest.TestCase):
    def setUp(self):
        self.card = SimpleNamespace(
            object_id="body", logical_object_id="body@2", ref="BODY", zone="battlefield",
            controller="B", owner="C", object_kind="card", zone_change_counter=2,
        )
        self.host = SimpleNamespace(
            active_seats=("A", "B", "C"), state=SimpleNamespace(cards={"body": self.card}, active_player="A"),
            _effective_card_data=lambda card: {
                "type_line": "Creature — Human", "power": "2", "toughness": "3", "colors": ["G"], "mana_value": 2,
            },
            _dispatch_semantic_event=Mock(),
        )

    def placement(self, event_id, before, after, actor="A", kind="hour"):
        amount = after - before
        event = SimpleNamespace(
            kind="counter.place", children=(), affected_object=SimpleNamespace(object_id="body"),
            event_id=event_id, payload={
                "target_zone": "battlefield", "target_logical_object_id": "body@2",
                "counter_name": kind, "amount": amount, "placing_player": actor,
            },
        )
        transition = CommittedCounterTransition(
            "body", "BODY", "body@2", "B", "C", kind, event_id, before, after,
        ) if amount else None
        return event, CounterPlacementResult("permanent", "body", kind, 1, amount, before, after, transition)

    def capture(self, *pairs):
        return capture_counter_placement_occurrences(
            self.host, tuple(event for event, result in pairs), reason="Committed placement",
            results=tuple(result for event, result in pairs),
        )

    def crossings(self, occurrences, condition):
        self.host._dispatch_semantic_event.reset_mock()
        dispatch_counter_placement_occurrences(
            self.host, occurrences, trigger_batch=[], subscribers={
                COUNTER_PLACEMENT_EVENT: [], SINGLE_COUNTER_EVENT: [], COUNTER_TRANSITION_EVENT: [self.card],
            },
        )
        return [
            context for call in self.host._dispatch_semantic_event.call_args_list
            for event, context in (call.args,)
            if event == COUNTER_TRANSITION_EVENT and semantic_event_condition_matches(
                self.host, condition, source=self.card, context=context,
            )
        ]

    def test_entry_actors_survive_control_change_and_group_across_placers(self):
        intrinsic, = intrinsic_entry_counter_effects(
            object_ref="BODY", destination_controller="B",
            counters=(IntrinsicEntryCounter("hour", 1, None, "122.6a"),),
        )
        explicit, = effect_entry_counter_effects(
            object_ref="BODY", counters=(EffectEntryCounter("hour", 2, "A", "SPELL", "122.6a"),),
        )
        first, second = intrinsic.operations[0], explicit.operations[0]
        rows = self.capture(
            self.placement("default", 0, first.amount, first.placing_player),
            self.placement("explicit", first.amount, first.amount + second.amount, second.placing_player),
        )
        self.card.controller = "C"
        self.assertEqual([("B", "B", 1), ("A", "B", 2)], [
            (row.context["placing_player"], row.context["controller"], row.context["amount"])
            for row in rows[:-1]
        ])
        crossing, = self.crossings(rows, source_counter_ordinal_condition("hour", 3))
        self.assertEqual((0, 3, "B"), (crossing["before"], crossing["after"], crossing["controller"]))
        self.assertEqual(["default", "explicit"], list(crossing["counter_event_ids"]))

    def test_third_counter_crosses_once_per_kind_and_incarnation(self):
        third = source_counter_ordinal_condition("hour", 3)
        pairs = (self.placement("first", 2, 3), self.placement("other", 0, 5, kind="charge"),
                 self.placement("second", 3, 5, actor="C"))
        rows = self.capture(*pairs)
        self.assertEqual(rows, self.capture(*pairs))
        crossing, = self.crossings(rows, third)
        self.assertEqual((2, 5, 3), (crossing["before"], crossing["after"], crossing["amount"]))
        self.assertEqual(["first", "second"], list(crossing["counter_event_ids"]))
        for before, after, expected in ((2, 5, 1), (2, 3, 1), (3, 5, 0), (0, 2, 0), (2, 2, 0)):
            with self.subTest(before=before, after=after):
                batch = self.capture(self.placement("one", before, after))
                self.assertEqual(expected, len(self.crossings(batch, third)))
        self.assertEqual([], self.crossings(rows, hour_threshold_condition()))
        self.assertEqual(1, len(self.crossings(self.capture(self.placement("clock", 11, 13)), hour_threshold_condition())))
        self.card.logical_object_id = "body@3"
        self.assertEqual([], self.crossings(rows, third))

    def test_partial_or_rebound_transition_batch_fails_before_dispatch(self):
        first = self.placement("a", 2, 3)
        event, result = self.placement("b", 3, 5)
        for changed in (
            replace(result, committed_transition=None),
            replace(result, before=2),
            replace(result, committed_transition=replace(result.committed_transition, incarnation="body@1")),
            replace(result, committed_transition=replace(result.committed_transition, event_id="another")),
        ):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "Counter transition"):
                self.capture(first, (event, changed))
        self.host._dispatch_semantic_event.assert_not_called()
        rows = self.capture(first, (event, result))
        self.assertEqual(1, len(self.crossings(rows, source_counter_ordinal_condition("hour", 3))))

    def test_removal_and_invalid_ordinals_do_not_create_crossings(self):
        with self.assertRaisesRegex(ValueError, "positive quantities"):
            self.placement("removed", 4, 2)
        for name, number in (("hour", True), ("hour", 0), ("hour", -1), ("hour", 3.0), ("Hour", 3), ("", 3)):
            with self.subTest(name=name, number=number), self.assertRaises(ValueError):
                source_counter_ordinal_condition(name, number)

    def test_missing_transition_is_rejected_only_for_enabled_provenance(self):
        from quorune.counter_transition_model import COUNTER_TRANSITION_CAPABILITY

        event, result = self.placement("a", 2, 5)
        missing = (event, replace(result, committed_transition=None))
        self.host.semantics = SimpleNamespace(programs_for_event=lambda event: (
            SimpleNamespace(capability_dependencies=(COUNTER_TRANSITION_CAPABILITY,)),
        ))
        legacy, = self.capture(missing)
        self.assertEqual(3, legacy.context["amount"])
        self.host.state.counter_quantity_provenance_version = 1
        with self.assertRaisesRegex(ValueError, "placement leaves"):
            self.capture(missing)
        self.assertEqual((), self.capture(self.placement("prevented", 2, 2)))

    def test_prevented_batch_cannot_publish_a_stale_crossing_or_mutate_the_queue(self):
        from quorune.counter_placement_events import dispatch_prepared_counter_events

        prevented, zero = self.placement("prevented", 2, 2)
        _, stale = self.placement("previous", 2, 5)
        prepared = SimpleNamespace(events=(prevented,))
        queue = ["prior trigger"]
        with self.assertRaisesRegex(ValueError, "no positive placement leaves"):
            dispatch_prepared_counter_events(
                self.host, prepared, reason="Rebound result", results=(stale,), trigger_batch=queue,
            )
        dispatch_prepared_counter_events(
            self.host, prepared, reason="Prevented entry", results=(zero,), trigger_batch=queue,
        )
        self.assertEqual(["prior trigger"], queue)
        self.host._dispatch_semantic_event.assert_not_called()
