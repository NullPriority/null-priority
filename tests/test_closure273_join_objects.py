import unittest
from types import SimpleNamespace

from quorune.declared_cast_cost_model import DECLARED_CAST_COSTS_FIELD as COSTS, DeclaredCastCostFacts
from quorune.impending_model import PAID_IMPENDING_FIELD
from quorune.model import CardInstance, StackItem
from quorune.zone_object_state import (
    face_down_exile_viewers, mark_library_card_exiled_face_down, mark_resolving_cast_facts,
    permanent_status, reset_card_after_zone_change, stack_entry_cast_facts, turn_card_face_down,
)


class Objects(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("id", "ref", "oracle", "Fixture", "A", "A", "stack")
        self.state = SimpleNamespace(cards={"id": self.card},
                                     players={p: SimpleNamespace(in_game=True) for p in "ABC"})
        self.item = StackItem("s", "r", "spell", "A", "Fixture", card_object_id="id",
                              x_value=2, context={COSTS: {"schema_version": 1, "choices": [
                                  {"kind": "bargain", "instance_id": key, "chosen": key == "first"}
                                  for key in ("first", "second")]}})

    def test_slots(self):
        card = self.card
        mark_resolving_cast_facts(card, self.item)
        self.item.context[COSTS]["choices"].reverse()
        facts = DeclaredCastCostFacts.from_dict(stack_entry_cast_facts(card)[COSTS])
        self.assertEqual(("first",), facts.chosen_instances())
        self.assertFalse(facts.chosen("bargain", "second"))
        reset_card_after_zone_change(card, destination="battlefield", stack_to_battlefield=True)
        card.zone = "battlefield"
        self.assertEqual(facts.to_dict(), card.annotations[COSTS])
        reset_card_after_zone_change(card, destination="hand", stack_to_battlefield=False)
        self.assertNotIn(COSTS, card.annotations)

    def test_invalid_packet(self):
        item = self.item
        item.context[PAID_IMPENDING_FIELD] = {}
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(self.card, item)
        self.assertFalse(self.card.annotations)
        del item.context[PAID_IMPENDING_FIELD]
        item.card_object_id = "other"
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(self.card, item)
        item.card_object_id = "id"
        item.context[COSTS]["choices"][0]["x"] = 4
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(self.card, item)
        self.assertFalse(self.card.annotations)

    def test_closure273_join_objects_Objects_exile(self):
        card = self.card
        card.zone = "exile"
        mark_library_card_exiled_face_down(card, viewer="B", cast_source="trigger")
        card.annotations.pop("temporary_play_permission")
        card.known_to.append("C")
        self.assertEqual({"B"}, face_down_exile_viewers(self.state, card))
        self.assertIsNone(permanent_status(card))
        card.zone_timestamp += 1
        self.assertFalse(face_down_exile_viewers(self.state, card))
        card.zone_timestamp -= 1
        card.zone_change_counter += 1
        self.assertFalse(face_down_exile_viewers(self.state, card))
        reset_card_after_zone_change(card, destination="hand", stack_to_battlefield=False)
        self.assertFalse(card.annotations)
        card.zone = "hand"
        self.assertIsNone(permanent_status(card))
        card.zone = "battlefield"
        turn_card_face_down(card)
        self.assertTrue(permanent_status(card).face_down)
        self.assertFalse(permanent_status(card).tapped)
        self.assertFalse(face_down_exile_viewers(self.state, card))
