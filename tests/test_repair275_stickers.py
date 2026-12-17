import unittest
from types import SimpleNamespace

from quorune.errors import GameRuleError
from quorune.rules.different_name_graveyard_return import (
    chosen_permanents_have_different_names, different_from, different_name_limits,
)
from quorune.rules.name_stickers import (
    ACCESS, PLACEMENTS, Marker, MarkerKind, MarkerPlacement, characteristic_effects,
    limited_registration, placement_choices, placement_view, printed_grants, stickered, unused_slots,
)

SHEET = "366e0a62-ff95-48d1-bc63-7995a393bc34"


class Repairs(unittest.TestCase):
    def test_aliases(self):
        self.assertTrue(different_from(("A",), ((), ("B",))))
        self.assertFalse(different_from((), (("A",),)))
        self.assertFalse(different_from(("A", "C"), ((), ("C", "B"))))
        for left, right, allowed in (((), ("A",), False), (("B",), (), False),
                                     (("A", "B"), ("B",), False), (("A",), ("B",), True)):
            rows = (("x", left), ("y", right))
            self.assertEqual(allowed, chosen_permanents_have_different_names(iter(rows)))
            self.assertEqual(allowed, not different_name_limits(iter(rows)))

    def test_repair275_stickers_Repairs_pool(self):
        with self.assertRaises(GameRuleError):
            limited_registration(opened=[SHEET, "unknown"], chosen=[SHEET])
        setup = limited_registration(opened=[SHEET, SHEET], chosen=[SHEET])
        player = SimpleNamespace(stats={ACCESS: setup})
        state = SimpleNamespace(players={"A": player}, cards={})
        self.assertEqual((), placement_choices(state, "A", None))
        art = Marker(SHEET, MarkerKind.ART, 0)
        card = SimpleNamespace(owner="A", zone="exile",
                               annotations={PLACEMENTS: [MarkerPlacement(art, 1).to_dict()]})
        state.cards["x"] = card
        self.assertNotIn(art, unused_slots(state, "A"))
        with self.assertRaises(ValueError):
            stickered(card, timestamp=True)
        self.assertTrue(stickered(card, sticker=art, timestamp=1))
        card.annotations.clear()
        card.zone = "hand"
        self.assertFalse(stickered(card))
        self.assertIn(art, unused_slots(state, "A"))

    def test_repair275_stickers_Repairs_copy(self):
        grant = Marker(SHEET, MarkerKind.ABILITY, 1)
        stats = Marker(SHEET, MarkerKind.STATS, 0)
        card = SimpleNamespace(zone="stack", object_id="one", logical_object_id="first",
                               is_card_object=False, annotations={PLACEMENTS: [
                                   MarkerPlacement(stats, 5).to_dict(),
                                   MarkerPlacement(grant, 2).to_dict()]})
        self.assertEqual((), characteristic_effects(card))
        self.assertEqual(("Vigilance", "Reach"), printed_grants(grant))
        self.assertEqual([{"sticker": grant.key}, {"sticker": stats.key}], placement_view(card))
        card.is_card_object = True
        self.assertEqual([2, 5, 5], [effect.timestamp for effect in characteristic_effects(card)])
        card.is_card_object = False
        card.zone = "battlefield"
        self.assertEqual([2, 5], [effect.timestamp for effect in characteristic_effects(card)])
