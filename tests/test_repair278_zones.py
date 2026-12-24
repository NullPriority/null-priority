from quorune.replacement.model import ReplaceableEvent
import unittest
from types import SimpleNamespace

from quorune.conditional_exile_return import retain_or_return_conditional_exile
from quorune.errors import GameRuleError
from quorune.linked_exile_return_model import CONDITIONAL_EXILE_CAST_VERSION
from quorune.model import CardInstance, StackItem
from quorune.spell_mana_counts import SpellManaSpentCounts
from quorune.zone_object_state import (
    face_down_exile_viewers, mark_library_card_exiled_face_down, mark_resolving_cast_facts,
)
from quorune.zone_transitions import ZoneTransitionOwner


class ZoneRepairs(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("o", "r", "oracle", "Example", "A", "A", "exile", zone_timestamp=1)
        self.state = SimpleNamespace(cards={"o": self.card}, players={
            seat: SimpleNamespace(in_game=True) for seat in ("A", "B")})
        self.host = SimpleNamespace(state=self.state, active_seats=("A", "B"))

    def test_stay(self):
        card = self.card
        mark_library_card_exiled_face_down(card, viewer="A")
        self.assertEqual(face_down_exile_viewers(self.state, card), {"A"})
        stay = card.annotations["library_exile_stay_v1"]
        stay["timestamp"] = True
        self.assertFalse(face_down_exile_viewers(self.state, card))
        stay.update(timestamp=1, viewer="B")
        card.known_to.append("B")
        self.assertFalse(face_down_exile_viewers(self.state, card))

    def test_repair278_zones_ZoneRepairs_payment(self):
        card = self.card
        card.zone = "stack"
        payment = SpellManaSpentCounts.from_payment(card, {"W": 2})
        item = StackItem("s", "sr", "spell", "A", "Example", card_object_id="o",
                         mana_spent_counts=payment, mana_colors_spent=("W",))
        mark_resolving_cast_facts(card, item)
        card.zone_change_counter += 1
        with self.assertRaises(ValueError):
            mark_resolving_cast_facts(card, item)

    def test_repair278_zones_ZoneRepairs_group(self):
        raw = dict(object_id="o", ref="r", logical_object_id=self.card.logical_object_id)
        effect = {"spec": {"schema_version": CONDITIONAL_EXILE_CAST_VERSION},
                  "_runtime_source": {"object_id": "src", "logical_object_id": "src:1"}}
        item = SimpleNamespace(controller="B", ref="spell")
        with self.assertRaises(ValueError):
            retain_or_return_conditional_exile(self.host, item, "pair", [raw, {}], effect)
        self.assertFalse(self.card.annotations)

    def test_repair278_zones_ZoneRepairs_batch(self):
        from quorune.semantic_runtime.zone_replacement_model import PreparedZoneChange
        plan = PreparedZoneChange("o", self.card.logical_object_id, "exile", "hand",
                                  None, "front", 1, 1, "hand", event=ReplaceableEvent("o", "zone.change", "A", {"destination": "hand"}))
        owner = ZoneTransitionOwner(self.host)
        owner._validate_move_origin("o", "hand", plan)
        self.card.zone_change_counter += 1
        with self.assertRaises(GameRuleError):
            owner._commit_simultaneous_zone_batch(
                [("o", "hand")], {"o": plan}, {}, {}, {}, {}, None, reason="return", log=False)
