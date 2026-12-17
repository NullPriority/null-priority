"""Authority, visibility and replay of CR 613.7g,m controller choices."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.transform_order_model import (
    TransformTimestampContinuation, TransformTimestampModelError, TransformTimestampOrderRequired,
    TransformTimestampRequest,
)
from quorune.transform_timestamp_model import ordered_transform_cards
from quorune.transform_timestamp_order import _choice_payload, _selected_order, select_transform_timestamp_cards


class TransformAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.cards = tuple(
            CardInstance(
                object_id=f"obj-{ref}", ref=ref, printed_name=f"name-{ref}", oracle_id=f"id-{ref}",
                owner="B", controller=actor, zone="battlefield", transform_count=index,
            )
            for index, (actor, ref) in enumerate((
                ("A", "A1"), ("D", "D1"), ("D", "D2"), ("C", "C1"), ("A", "A2"),
            ))
        )
        self.host = SimpleNamespace(
            state=SimpleNamespace(cards={card.object_id: card for card in self.cards}, timestamp_sequence=40),
            apnap_order=lambda: ("C", "D", "A", "B"),
        )
        self.ordered = ordered_transform_cards(self.cards, self.host.apnap_order())
        self.counts = {card.object_id: card.transform_count for card in self.ordered}

    def select(self):
        return select_transform_timestamp_cards(
            self.host, self.ordered, reason="simultaneous transformations",
            day_night_instruction=False, expected_counts=self.counts,
        )

    def request(self):
        with self.assertRaises(TransformTimestampOrderRequired) as captured:
            self.select()
        return captured.exception.request

    def frame(self):
        return TransformTimestampContinuation(
            request=self.request(),
            context={"active_player": "C", "turn_sequence": 4, "phase_index": 1, "phase": "main", "step": "main"},
            resume_kind="stabilize", priority_player="C", held_triggers=(),
        )

    def test_each_trigger_count_is_bound_and_day_night_can_omit_snapshots(self):
        request = self.request()
        wire = request.to_dict()
        self.assertEqual(request, TransformTimestampRequest.from_dict(wire))
        self.assertEqual(self.counts, wire["expected_counts"])
        for malformed in (
            {}, {k: v for k, v in self.counts.items() if k != "obj-A1"},
            {**self.counts, "obj-A1": True}, {**self.counts, "obj-D1": 8},
            {**self.counts, "foreign": 0},
        ):
            with self.assertRaises(TransformTimestampModelError):
                TransformTimestampRequest.from_dict({**wire, "expected_counts": malformed})
        automatic = replace(request, day_night_instruction=True, expected_counts={})
        self.assertEqual(automatic, TransformTimestampRequest.from_dict(automatic.to_dict()))
        with self.assertRaises(TransformTimestampModelError):
            replace(automatic, expected_counts={"obj-D1": 0})
        self.assertEqual(40, self.host.state.timestamp_sequence)

    def test_hidden_phased_and_impostor_subjects_never_reach_choice_projection(self):
        wire = self.request().to_dict()
        for mutation in ({"face_down": True}, {"phased_out": True}, {"zone": "hand"},
                         {"ref": "D1"}, {"controller": ""}, {"transform_count": -1}):
            subjects = [{**wire["subjects"][0], **mutation}, *wire["subjects"][1:]]
            with self.assertRaises(TransformTimestampModelError):
                TransformTimestampRequest.from_dict({**wire, "subjects": subjects})
        self.assertEqual(40, self.host.state.timestamp_sequence)

    def test_controller_order_payload_and_replay_preserve_apnap(self):
        first = self.frame()
        self.assertEqual(("D", ("D1", "D2")), first.current_choice)
        payload = _choice_payload(first)
        self.assertEqual(["D1", "D2"], [item["id"] for item in payload["cards"]])
        self.assertEqual([], payload["previous_orders"])
        self.assertNotIn("name-A1", repr(payload))
        self.assertNotIn("obj-C1", repr(payload))
        for illegal in (("A2", "D1"), ("D1", "D1"), ("D2",)):
            with self.assertRaises(TransformTimestampModelError):
                first.with_order(illegal)
        second = first.with_order(("D2", "D1"))
        restored = TransformTimestampContinuation.from_dict(second.to_dict())
        self.assertEqual(second, restored)
        self.assertEqual(("A", ("A1", "A2")), restored.current_choice)
        after = _choice_payload(restored)
        self.assertEqual(["A1", "A2"], [item["id"] for item in after["cards"]])
        self.assertEqual([{"controller": "D", "cards": ["D2", "D1"]}], after["previous_orders"])
        complete = restored.with_order(("A2", "A1"))
        self.assertEqual(("obj-C1", "obj-D2", "obj-D1", "obj-A2", "obj-A1"), complete.ordered_ids)
        for frame in (complete, TransformTimestampContinuation.from_dict(complete.to_dict())):
            frame.request.validate_current(self.host)
            with _selected_order(frame):
                self.assertEqual(frame.ordered_ids, tuple(card.object_id for card in self.select()))
        self.assertEqual(40, self.host.state.timestamp_sequence)

    def test_retained_batch_rejects_reincarnation_even_after_final_order(self):
        complete = self.frame().with_order(("D1", "D2")).with_order(("A1", "A2"))
        card = self.host.state.cards["obj-D1"]
        card.zone_change_counter += 1
        before = card.to_dict()
        with self.assertRaises(TransformTimestampModelError):
            complete.request.validate_current(self.host)
        with self.assertRaises(GameRuleError):
            with _selected_order(complete):
                self.select()
        self.assertEqual(before, card.to_dict())
        self.assertEqual(40, self.host.state.timestamp_sequence)
        card.zone_change_counter -= 1
        self.host.apnap_order = lambda: ("A", "B", "C", "D")
        with self.assertRaises(TransformTimestampModelError):
            complete.request.validate_current(self.host)
        self.assertEqual(40, self.host.state.timestamp_sequence)
