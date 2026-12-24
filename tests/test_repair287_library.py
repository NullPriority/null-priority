import unittest
from copy import deepcopy
from types import SimpleNamespace as NS

from quorune.model import CardInstance
from quorune.projection import StateProjector
from quorune.semantic_runtime.action_permissions import hold_library_tops
from quorune.zone_object_state import face_down_exile_viewers, mark_library_card_exiled_face_down


class LibraryPrivacy(unittest.TestCase):
    def setUp(self):
        self.state = NS(game_id="g", players={
            seat: NS(in_game=True, zones={"library": ["x", "y"] if seat == "A" else []})
            for seat in "ABC"
        }, cards={key: CardInstance(key, key, "oracle", "Fixture", "A", "A", "library")
                  for key in "xy"})

    def test_remembered_top(self):
        self.state.cards["x"].known_to = ["A", "B"]
        staged = deepcopy(self.state)
        player = staged.players["A"]
        player.zones["library"].pop()
        view = NS(state=staged, library_top_visibility_resolver=lambda owner, viewer: False,
                  _process_draw_view=lambda card, principal: None)

        def top(seats, public=False):
            return StateProjector._known_library_top(
                view, player=player, player_seat="A", view_seats=set(seats), public_top=public)

        with hold_library_tops(self.state):
            self.assertFalse(top("A"))
            self.assertFalse(top("B"))
            self.assertFalse(top("", True))
            self.assertFalse(StateProjector._card_visible(view, staged.cards["x"], "pilot:A"))
        self.assertEqual([staged.cards["x"]], top("B"))
        self.assertFalse(top("C"))
        self.assertEqual([staged.cards["x"]], top("", True))

    def test_independent_look(self):
        card = self.state.cards["x"]
        card.zone = "exile"
        mark_library_card_exiled_face_down(card, viewer="B", cast_source="S")
        card.annotations["temporary_play_permission"] = {"player": "C", "duration": "end_of_turn"}
        restored = deepcopy(self.state)
        card = restored.cards["x"]
        view = NS(state=restored, _view_seats_for=lambda principal: {principal},
                  _process_draw_view=lambda card, principal: None,
                  _face_down_exile_viewers=lambda c: face_down_exile_viewers(restored, c))
        for seat in "ABC":
            self.assertEqual(seat == "B", StateProjector._card_visible(view, card, seat))
        card.annotations.pop("temporary_play_permission")
        self.assertEqual({"B"}, face_down_exile_viewers(restored, card))
        card.known_to.clear()
        self.assertFalse(StateProjector._card_visible(view, card, "B"))
        card.known_to.append("B")
        card.zone_change_counter += 1
        self.assertFalse(face_down_exile_viewers(restored, card))
