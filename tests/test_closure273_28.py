"""Projection must separate permanent status from private identity."""

import unittest

from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.projection import StateProjector
from quorune.rules.copied_flip_faces import FLIPPED_STATUS


class StatusProjectionTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("obj", "ref", "secret-id", "Private", "A", "B", "battlefield",
                                 face_down=True, known_to=["A", "C"])
        players = {seat: PlayerState(seat, seat) for seat in "ABCD"}
        self.state = GameState("projection", GameConfig(), players, {"obj": self.card},
                               {}, {}, list(players), None, None)
        self.view = StateProjector(None, self.state)

    def test_public_status_survives_copy_tap_and_phasing(self):
        card = self.card
        card.annotations.update({FLIPPED_STATUS: True, "copy_overrides": {"name": "Private"}})
        card.phased_out = True
        self.assertTrue(self.view._card_visible(card, "pilot:B"))
        for tapped in (False, True):
            card.tapped = tapped
            for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                row = self.view._obj(card, viewer)
                self.assertEqual((1, 1, True, tapped),
                                 (row["flip"], row["fd"], row["phased_out"], bool(row.get("tap"))))
                self.assertEqual("?", row["n"])
                self.assertNotIn("cid", row)
                self.assertNotIn("Private", str(row))
                self.assertEqual(row, self.view._obj(card, viewer))
        card.annotations[FLIPPED_STATUS] = False
        self.assertNotIn("flip", self.view._obj(card, "spectator"))

    def test_face_down_exile_has_no_permanent_status(self):
        self.card.zone = "exile"
        self.card.tapped = True
        self.card.annotations[FLIPPED_STATUS] = True
        row = self.view._obj(self.card, "spectator")
        self.assertEqual(1, row["fd"])
        self.assertFalse({"tap", "flip", "cid"} & row.keys())

    def test_only_unique_spell_controller_can_inspect(self):
        self.card.zone = "stack"
        item = StackItem("id", "stackref", "spell", "D", "Private", card_object_id="obj")
        self.state.stack.append(item)
        def viewers():
            return [seat for seat in "ABCD" if self.view._card_visible(self.card, "pilot:" + seat)]
        self.assertEqual(["D"], viewers())
        item.controller = "C"
        self.assertEqual(["C"], viewers())
        self.state.stack.append(item)
        self.assertEqual([], viewers())
        self.state.stack.pop()
        item.kind = "ability"
        self.assertEqual([], viewers())
