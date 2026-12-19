"""CR 709.5f, g, i. Exercise effect choices separately from paid actions."""

from dataclasses import replace
import unittest
from unittest.mock import patch

import test_nonmodal_face_mana_value as rooms
from quorune.model import StackItem
from quorune.rules.room_unlock import commit_room_change, room_effect_choices
from quorune.selection.target_query import target_snapshot


LOCK = "Lock a door of target Room."
OPEN = "Unlock a door of target Room."
BOTH = "Unlock all doors of target Room."
LEFT = "Bottomless Pool"
RIGHT = "Locker Room"


class RoomResolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = rooms.NonmodalFaceManaValueRuntimeTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.fixture = fixture()

    def setUp(self):
        fixture = self.fixture
        session = fixture.session(20204719)
        self.host = session.engine
        room = fixture.add(self.host, LEFT + " // " + RIGHT, zone="hand")
        fixture.prepare(session, mana={"U": 1})
        fixture.checkpoint(session)
        fixture.cast_room_half(session, room, LEFT)
        self.state = session.state
        self.room = self.state.cards[room.object_id]
        self.item = StackItem(stack_id="effect1", ref="e1", kind="spell",
                              controller="B", label="Door", targets=[self.room.ref])
        self.item.context["target_snapshots"] = {
            self.room.ref: target_snapshot(self.host, self.room.ref),
        }
        self.batch = []
        self.start = len(self.state.events)

    def choices(self, clause):
        return room_effect_choices(self.host, self.room, item=self.item, clause=clause)

    def commit(self, choice, clause):
        commit_room_change(self.host, choice, trigger_batch=self.batch,
                           item=self.item, clause=clause)

    def events(self):
        return [(row.code, row.actor, row.details.get("door"))
                for row in self.state.events[self.start:] if row.code.startswith("room.")]

    def test_other_player_chooses_free_and_lock_updates_characteristics(self):
        self.assertEqual("A", self.room.controller)
        mana = dict(self.state.players["B"].mana_pool)
        choice, = self.choices(OPEN)
        self.assertEqual(("B", RIGHT), (choice.actor, choice.face))
        self.commit(choice, OPEN)
        self.assertEqual((), self.choices(OPEN))
        self.assertEqual((), self.choices(BOTH))
        self.assertEqual([("room.door_unlocked", "B", RIGHT),
                          ("room.fully_unlocked", "B", None)], self.events())
        left, right = self.choices(LOCK)
        self.assertEqual((LEFT, RIGHT), (left.face, right.face))
        self.commit(left, LOCK)
        self.assertEqual(RIGHT, self.host._effective_card_data(self.room)["name"])
        with self.assertRaises(ValueError):
            self.commit(right, LOCK)
        self.assertEqual(mana, dict(self.state.players["B"].mana_pool))
        self.assertEqual(("room.door_locked", "B", LEFT), self.events()[-1])

    def test_simultaneous_gain_and_partial_gain_have_distinct_events(self):
        only, = self.choices(LOCK)
        self.commit(only, LOCK)
        self.assertEqual((), self.choices(LOCK))
        self.assertEqual("", self.host._effective_card_data(self.room)["name"])
        left, right = self.choices(OPEN)
        self.assertEqual((LEFT, RIGHT), (left.face, right.face))
        both, = self.choices(BOTH)
        self.assertIsNone(both.face)
        self.commit(both, BOTH)
        self.assertEqual([("room.door_locked", "B", LEFT),
                          ("room.door_unlocked", "B", LEFT),
                          ("room.door_unlocked", "B", RIGHT),
                          ("room.fully_unlocked", "B", None)], self.events())
        with self.assertRaises(ValueError):
            self.commit(both, BOTH)
        for _ in range(2):
            self.commit(self.choices(LOCK)[0], LOCK)
        self.commit(self.choices(OPEN)[1], OPEN)
        self.assertEqual(("room.door_unlocked", "B", RIGHT), self.events()[-1])
        self.assertEqual(1, sum(code == "room.fully_unlocked" for code, _, _ in self.events()))

    def test_rebinds_live_source_and_public_target_before_mutation(self):
        choice, = self.choices(OPEN)
        initial = self.room.shared_type_doors
        for attr, value in (("controller", "C"), ("stack_id", "other"),
                            ("targets", []), ("targets", [self.room.ref] * 2)):
            with self.subTest(attr=attr), patch.object(self.item, attr, value):
                with self.assertRaises(ValueError):
                    self.commit(choice, OPEN)
        for clause in (LOCK, BOTH, OPEN + " Draw a card."):
            with self.subTest(clause=clause), self.assertRaises(ValueError):
                self.commit(choice, clause)
        with self.assertRaises(ValueError):
            commit_room_change(self.host, choice, trigger_batch=self.batch)
        for attr, value in (("controller", "D"), ("phased_out", True), ("face_down", True),
                            ("zone_change_counter", self.room.zone_change_counter + 1)):
            with self.subTest(attr=attr), patch.object(self.room, attr, value):
                with self.assertRaises(ValueError):
                    self.commit(choice, OPEN)
        visible = self.host._public_object_query_result(self.room)
        with patch.object(self.host, "_public_object_query_result",
                          return_value=replace(visible, subtypes=())):
            with self.assertRaises(ValueError):
                self.commit(choice, OPEN)
        self.assertEqual(initial, self.room.shared_type_doors)
        self.assertEqual(self.start, len(self.state.events))
        self.assertEqual([], self.batch)

    def test_missing_and_revalidated_away_slots_cannot_offer_choices(self):
        snapshot = self.item.context["target_snapshots"][self.room.ref]
        for context in (
            {},
            {"target_snapshots": {self.room.ref: {**snapshot, "zone_change_counter": None}}},
            {"target_snapshots": {self.room.ref: snapshot}, "targets_revalidated": True,
             "target_groups": {"target": []}},
        ):
            with self.subTest(context=context), patch.object(self.item, "context", context):
                with self.assertRaises(ValueError):
                    self.choices(OPEN)
        self.assertEqual((LEFT,), self.room.shared_type_doors.unlocked)
        self.assertEqual(self.start, len(self.state.events))
