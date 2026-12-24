import unittest

from quorune.model import CardInstance
from quorune.object_query import ObjectQuerySpec, object_query_result, query_objects
from quorune.replacement.model import AffectedObject


class ControllerContextTests(unittest.TestCase):
    @staticmethod
    def card(zone, index=0, kind="card"):
        return CardInstance(
            f"id{index}", f"P-{index}", "custom-token:identity", "Fixture",
            "A", "B", zone, object_kind=kind,
        )

    @staticmethod
    def row(card):
        return object_query_result(
            card, {}, type_parts=(("artifact",), (), ()),
            known_to_actor=card.zone != "hand", attached_to_ref=None,
        )

    def test_theft_departure_and_restore(self):
        card = self.card("battlefield")
        original = self.row(card)
        snapshot = card.to_dict()
        card.controller = "C"
        stolen = self.row(card)
        self.assertEqual(("B", "C"), (original.controller, stolen.controller))
        self.assertEqual("C", stolen.asked_controller)
        card.zone = "graveyard"
        departed = self.row(card)
        self.assertIsNone(departed.controller)
        self.assertEqual("A", departed.asked_controller)
        self.assertEqual("C", card.controller)
        self.assertEqual(original, self.row(CardInstance.from_dict(snapshot)))

    def test_chooser_and_hidden_card(self):
        card = self.card("hand")
        hidden = self.row(card)
        self.assertFalse(hidden.known_to_actor)
        self.assertIsNone(hidden.controller)
        self.assertEqual("A", hidden.asked_controller)
        for zone, expected in (("hand", "A"), ("stack", "B"), ("battlefield", "B")):
            card.zone = zone
            row = self.row(card)
            affected = AffectedObject(row.object_id, row.owner, row.controller)
            self.assertEqual(expected, affected.chooser)
            self.assertEqual(expected, row.asked_controller)
            self.assertEqual(affected, AffectedObject.from_dict(affected.to_dict()))

    def test_mixed_table_never_matches_stale_seats(self):
        zones = ("stack", "graveyard", "hand", "exile", "library", "battlefield",
                 "command", "graveyard")
        rows = tuple(self.row(self.card(zone, i)) for i, zone in enumerate(zones))
        spec = ObjectQuerySpec(controller="B")
        self.assertEqual((rows[0], rows[5]), query_objects(rows, spec))
        self.assertEqual(query_objects(iter(rows), spec), query_objects(rows, spec))
        stolen = ObjectQuerySpec(zones=("battlefield",), controlled_by_nonowner=True)
        self.assertEqual((rows[5],), query_objects(rows, stolen))
        self.assertEqual((), query_objects(rows, ObjectQuerySpec(controller="A")))
        self.assertEqual(rows, query_objects(rows, ObjectQuerySpec(owner="A")))

    def test_command_emblem_and_copies(self):
        emblem = self.card("command", kind="emblem")
        emblem.owner = emblem.controller
        self.assertEqual("B", self.row(emblem).controller)
        self.assertIsNone(self.row(self.card("command")).controller)
        for kind, zone, expected in (("card_copy", "exile", None),
                                     ("spell_copy", "stack", "B"),
                                     ("token", "battlefield", "B")):
            row = self.row(self.card(zone, kind=kind))
            self.assertEqual(expected, row.controller)
            self.assertFalse(row.physical_card)
            self.assertEqual(("artifact",), row.types)
