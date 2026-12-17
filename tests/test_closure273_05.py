import unittest
from dataclasses import replace

from test_impl255_03 import printing
from quorune.physical_face_layout import reference_faces
from quorune.rules.composition_faces import _PhysicalSides, _flip_half


class PrintedPairTests(unittest.TestCase):
    def test_partial_reverse_and_flip_are_not_full_sides(self):
        for layout in ("meld", "flip", "split", "reversible_card"):
            self.assertIsNone(_PhysicalSides.read(printing(layout=layout)))
        for layout in ("transform", "modal_dfc"):
            self.assertEqual("Second", _PhysicalSides.read(printing(layout=layout)).back[0])
        flip = printing(layout="flip")
        self.assertEqual(("Second", "Artifact Creature"), _flip_half(flip, True))
        self.assertEqual(("First", "Creature"), _flip_half(flip, False))

    def test_invalid_unselected_half_blocks_both_projections(self):
        card = printing()
        for change in (dict(name="First"), dict(name="  "), dict(name=1),
                       dict(name=" First"), dict(type_line=True), dict(type_line=" ")):
            damaged = replace(card, faces=(card.faces[0], {**card.faces[1], **change}))
            with self.assertRaises(ValueError):
                _PhysicalSides.read(damaged)
            with self.assertRaises(ValueError):
                _flip_half(replace(damaged, layout="flip"), False)

    def test_contradictory_printing_cannot_claim_modern_marks(self):
        card = printing("bro", "2022-11-18")
        marks = [view["face_mark"] for view in reference_faces(card)]
        self.assertEqual(["one_white_triangle_up_in_black_circle",
                          "one_white_triangle_down_in_black_circle"],
                         [mark["symbol"] for mark in marks])
        self.assertEqual(["upper_left", "upper_right"], marks[1]["allowed_positions"])
        for damaged in (replace(card, raw={"layout": "meld", "set": "bro"}),
                        replace(card, released_at=False)):
            self.assertEqual([None, None], [view["face_mark"]["symbol"]
                                           for view in reference_faces(damaged)])
