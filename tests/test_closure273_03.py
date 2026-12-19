import unittest
from types import SimpleNamespace

from quorune.characteristic_fragments import CharacteristicQuantityScope as Scope, CharacteristicQuantitySpec
from quorune.dynamic_characteristics import query_characteristic_count
from quorune.model import CardInstance
from quorune.object_query import ObjectQuerySpec, object_query_result, query_objects


class ControllerRequests(unittest.TestCase):
    def setUp(self):
        players = {
            seat: SimpleNamespace(life=life, in_game=True, zones={"hand": [object() for _ in range(size)]})
            for seat, life, size in (("A", 14, 3), ("B", 9, 1), ("C", 22, 4))
        }
        self.host = SimpleNamespace(state=SimpleNamespace(players=players))
        self.card = CardInstance("id", "P", "custom-token:identity", "Fixture", "A", "B", "battlefield")

    def test_hand_count_after_control_change_and_departure(self):
        quantity = CharacteristicQuantitySpec(Scope.CONTROLLER_ZONE, ObjectQuerySpec(zones=("hand",)))
        snapshot = self.card.to_dict()
        for zone, count in (("battlefield", 1), ("stack", 1), ("hand", 3), ("exile", 3),
                            ("library", 3), ("graveyard", 3), ("command", 3)):
            self.card.zone = zone
            row = object_query_result(self.card, {}, type_parts=((), (), ()),
                                      known_to_actor=False, attached_to_ref=None)
            for source in (self.card, row):
                self.assertEqual(count, query_characteristic_count(self.host, source, quantity))
            self.assertEqual((), query_objects((row,), ObjectQuerySpec(controller="A")))
            self.assertEqual("B", self.card.controller)
        restored = CardInstance.from_dict(snapshot)
        self.assertEqual(1, query_characteristic_count(self.host, restored, quantity))

    def test_capture_respects_departure_zone(self):
        from quorune.target_source import capture_targeting_source

        self.card.zone = "graveyard"
        facts = {"type_line": "Creature"}
        current = capture_targeting_source(self.host, self.card, characteristics=facts)
        prior = capture_targeting_source(self.host, self.card, zone="battlefield", characteristics=facts)
        self.assertEqual(("A", "B"), (current.controller, prior.controller))
        self.assertEqual("graveyard", self.card.zone)

    def test_life_total_ignores_former_controller(self):
        quantity = CharacteristicQuantitySpec(Scope.CONTROLLER_LIFE_TOTAL, schema_version=4)
        self.card.controller = "C"
        self.assertEqual(22, query_characteristic_count(self.host, self.card, quantity))
        self.card.zone = "graveyard"
        self.assertEqual(14, query_characteristic_count(self.host, self.card, quantity))
        self.assertEqual("C", self.card.controller)
