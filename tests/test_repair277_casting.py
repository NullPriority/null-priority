import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.drawing.miracle_discovery import discover_miracle_draw
from quorune.drawing.miracle_model import FixedMiracleCost
from quorune.model import CardInstance


class CastingRepairTests(unittest.TestCase):
    def test_off_turn_first_draw_requires_unique_top(self):
        card = CardInstance("object", "ref", "oracle", "Witness", "A", "A", "library")
        library = ["other", card.object_id]
        player = SimpleNamespace(zones={"library": library}, stats={})
        state = SimpleNamespace(players={"A": player}, turn_sequence=2, active_player="B",
                                cards={card.object_id: card})
        host = SimpleNamespace(state=state, active_seats=["A", "B", "C", "D"])
        declaration = ("fixture", FixedMiracleCost.from_cost_text("{R}"))
        with patch("quorune.drawing.miracle_discovery.current_miracle_declaration",
                   return_value=declaration) as lookup:
            def draw():
                return discover_miracle_draw(host, player="A", event_id="draw")

            self.assertEqual("B", draw().turn_anchor)
            library.insert(0, card.object_id)
            self.assertIsNone(draw())
            library.pop(0)
            player.stats["cards_drawn_by_turn"] = {"2": 1}
            self.assertIsNone(draw())
            lookup.assert_called_once_with(host, card)

    def test_donated_evoke_requires_original_incarnation(self):
        from quorune.evoke import evoke_sacrifice_effects

        item = SimpleNamespace(controller="A", source_object_id="obj", context={
            "evoke": True, "evoke_source_identity_version": 3, "source_logical_object_id": "obj@1"})
        card = SimpleNamespace(object_id="obj", ref="C1", controller="B", zone="battlefield",
                               phased_out=False, logical_object_id="obj@1")
        effects = evoke_sacrifice_effects(item, {"obj": card})
        self.assertEqual(1, len(effects))
        self.assertIs(True, effects[0]["current_controller_sacrifices"])
        self.assertEqual("C1", effects[0]["card"])
        card.logical_object_id = "obj@3"
        self.assertEqual([], evoke_sacrifice_effects(item, {"obj": card}))
