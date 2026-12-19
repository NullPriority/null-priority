from types import SimpleNamespace
from unittest import TestCase

from quorune.carddb import CardRecord
from quorune.carddb_characteristics import library_reveal_printed_identity
from quorune.composition_face_changes import _prevents_turn_face_down
from quorune.library_search_model import printed_mana_cost_artifact_search_candidate_matches
from quorune.rules.composition_faces import has_full_printed_sides, physical_card_transform_faces


class LayoutTests(TestCase):
    def test_layout_callers(self):
        pair = tuple(dict(name=n, type_line="Creature", mana_cost=m)
                     for n, m in (("Front", "{1}"), ("Reverse", "{4}")))
        card = SimpleNamespace(oracle_id="id", active_face=None, face_down=False)
        for layout in ("transform", "modal_dfc", "meld", "split"):
            with self.subTest(layout=layout):
                record = CardRecord("id", "Combined", "{4}", 4, "Instant", "", None, None,
                                    None, None, (), (), (), (), layout, "", {}, pair, {})
                host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=lambda _: record),
                                       _type_parts=lambda _: ({"creature"}, set(), set()))
                full = layout in ("transform", "modal_dfc")
                self.assertEqual(has_full_printed_sides(record), full)
                self.assertEqual(_prevents_turn_face_down(host, card, token=False), layout != "split")
                self.assertEqual(library_reveal_printed_identity(record)[0],
                                 "Combined" if layout == "split" else "Front")
                self.assertEqual(printed_mana_cost_artifact_search_candidate_matches(
                    record, zone="library"), layout != "split")
                for current, other in (("Front", "Reverse"), ("Reverse", "Front")):
                    card.active_face = current
                    self.assertEqual(physical_card_transform_faces(host, card, record),
                                     (current, other) if full else None)
                    self.assertEqual(card.active_face, current)
                card.face_down = True
                self.assertIsNone(physical_card_transform_faces(host, card, record))
                card.face_down = False

    def test_incomplete_sides(self):
        front = dict(name="Front", type_line="Creature")
        for faces in ((), (front,), (front, front), (front, {})):
            self.assertFalse(has_full_printed_sides(SimpleNamespace(layout="transform", faces=faces)))
