from types import SimpleNamespace as Row
from unittest import TestCase

from quorune.commander import current_commander_objects
from quorune.rules.owned_commander_occurrences import CONTROLLED_ENTRY_FIELD, owned_commander_occurrence_holds


class CommanderReferenceTests(TestCase):
    def test_scopes(self):
        zones = ("library", "hand", "stack", "battlefield", "exile", "graveyard", "command")
        state = Row(cards={z: Row(owner="A", controller="B", zone=z, is_commander=True) for z in zones})
        self.assertEqual(list(state.cards.values()), list(current_commander_objects(state, "A")))
        for zone in zones:
            self.assertEqual([state.cards[zone]], list(current_commander_objects(state, "A", zone=zone)))
        self.assertEqual([], list(current_commander_objects(state, "B")))
        self.assertEqual([state.cards["battlefield"]], list(current_commander_objects(state, None, controller="B")))
        state.cards["battlefield"].phased_out = True
        self.assertEqual([], list(current_commander_objects(state, None, controller="B")))
        with self.assertRaises(ValueError):
            list(current_commander_objects(state, None, controller="B", zone="hand"))

    def test_stale_control(self):
        leader = Row(owner="A", controller="B", zone="battlefield", ref="leader",
                     logical_object_id="oid", is_commander=True)
        host = Row(state=Row(cards={"id": leader}, players=("A", "B", "C")))
        event = {"from": "command", "to": "battlefield", "controller": "B",
                 "card": "leader", "card_object_identity": "oid"}
        condition = {"field": CONTROLLED_ENTRY_FIELD, "op": "truthy", "value": True}
        args = host, Row(controller="B"), condition, event
        self.assertTrue(owned_commander_occurrence_holds(*args))
        leader.controller = "C"
        self.assertFalse(owned_commander_occurrence_holds(*args))
