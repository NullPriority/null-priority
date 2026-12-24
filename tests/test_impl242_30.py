import unittest
from types import SimpleNamespace

from quorune.entry_results import EntryFacePlan, plan_entry_face
from quorune.linked_exile_return import (
    owner_front_return_entries, return_tapped_transformed_graveyard_card, transformed_return_face,
)


def physical(front, back, layout="modal_dfc"):
    return SimpleNamespace(layout=layout, faces=(
        {"name": "First", "type_line": front},
        {"name": "Second", "type_line": back},
    ))


class EntryFaceTests(unittest.TestCase):
    def test_blink_ignores_departed_back_and_skips_impossible_front(self):
        records = {
            "a": physical("Creature", "Land", "transform"),
            "b": physical("Instant", "Land"),
            "c": physical("Land", "Sorcery"),
            "d": SimpleNamespace(layout="normal"),
        }
        host = SimpleNamespace(card_record=lambda card: records[card.object_id])
        cards = [SimpleNamespace(object_id=k, zone="exile", active_face="Second", annotations={})
                 for k in records]
        for _ in range(2):
            allowed, faces = owner_front_return_entries(host, cards)
            self.assertEqual((cards[0], cards[2], cards[3]), allowed)
            self.assertEqual({"a": "First", "c": "First"}, faces)
            self.assertEqual(["Second"] * 4, [card.active_face for card in cards])
            self.assertEqual(["exile"] * 4, [card.zone for card in cards])

    def test_explicit_back_uses_destination_type(self):
        record = physical("Sorcery", "Legendary Creature")
        for instruction in ("converted", "transformed"):
            self.assertEqual(EntryFacePlan("battlefield", "Second"),
                             plan_entry_face(record, origin="exile", instruction=instruction))
            self.assertEqual(EntryFacePlan(None), plan_entry_face(
                SimpleNamespace(layout="normal"), origin="graveyard", instruction=instruction))
        self.assertEqual("Second", transformed_return_face(record))
        self.assertIsNone(transformed_return_face(physical("Land", "Instant")))

    def test_stack_impossible_face_redirects_only_from_stack(self):
        record = physical("Creature", "Sorcery")
        for zone in ("hand", "library", "command", "graveyard", "exile"):
            self.assertEqual(EntryFacePlan(None), plan_entry_face(record, origin=zone, face="Second"))
            self.assertEqual(EntryFacePlan("battlefield", "First"), plan_entry_face(record, origin=zone))
        self.assertEqual(EntryFacePlan("graveyard"), plan_entry_face(record, origin="stack", face="Second"))
        self.assertEqual(EntryFacePlan("battlefield", "First"),
                         plan_entry_face(record, origin="stack", face="First"))
        self.assertEqual(EntryFacePlan(None), plan_entry_face(record, origin="stack", face="unknown"))

    def test_physical_record_wins_over_copy_on_return(self):
        from unittest.mock import Mock

        copy = physical("Creature", "Land")
        original = physical("Instant", "Land")
        card = SimpleNamespace(object_id="a", zone="exile", oracle_id="original",
                               annotations={"copy_overrides": {"name": "First"}})
        db = Mock()
        db.by_oracle_id.return_value = original
        host = SimpleNamespace(card_db=db, card_record=Mock(return_value=copy))
        self.assertEqual(((), {}), owner_front_return_entries(host, (card,)))
        db.by_oracle_id.assert_called_once_with("original")
        host.card_record.assert_not_called()

    def test_incomplete_or_ambiguous_faces_cannot_force_a_move(self):
        bad = physical("Sorcery", "Land")
        bad.faces[1]["name"] = "First"
        for record in (bad, SimpleNamespace(layout="transform", faces=(None, None)),
                       SimpleNamespace(layout="modal_dfc", faces=())):
            with self.subTest(record=record):
                self.assertEqual(EntryFacePlan(None), plan_entry_face(record, origin="stack", face="First"))
                self.assertIsNone(transformed_return_face(record))
        record = physical("Land", "Creature")
        self.assertEqual(EntryFacePlan(None), plan_entry_face(
            record, origin="exile", face="First", instruction="transformed"))

    def test_failed_return_never_requests_a_zone_event(self):
        from unittest.mock import Mock

        card = SimpleNamespace(is_card_object=True, is_token=False, owner="D", oracle_id="physical",
                               object_id="source", zone="graveyard")
        intent = SimpleNamespace(new_controller="D", actor="B", reason="return",
                                 semantic_events=True, transition_kind="effect")
        db = Mock()
        host = SimpleNamespace(card_db=db, move_card=Mock())
        for record in (SimpleNamespace(layout="normal"), physical("Land", "Instant"),
                       SimpleNamespace(layout="transform", faces=({},))):
            db.by_oracle_id.return_value = record
            self.assertEqual("", return_tapped_transformed_graveyard_card(host, card, intent, ()))
            host.move_card.assert_not_called()
        db.by_oracle_id.return_value = physical("Sorcery", "Land")
        host.move_card.return_value = SimpleNamespace(zone="battlefield", ref="new")
        self.assertEqual("new", return_tapped_transformed_graveyard_card(host, card, intent, ()))
        host.move_card.assert_called_once_with(
            "source", "battlefield", controller="D", putting_player="B", enter_face="Second",
            tapped=True, reason="return", semantic_events=True, replacement_selections=(),
            transition_kind="effect",
        )
