import unittest
from types import SimpleNamespace as NS

from quorune.pawprint_modes import PAWPRINT_SELECTION_FIELD, REPEATABLE_MODE_SELECTION_FIELD
from quorune.selection.target_query import TargetSlotQuery, target_identity_matches_snapshot
from quorune.targets import mode_effects


class TargetClosure(unittest.TestCase):
    def test_incarnation(self):
        card = NS(ref="r", zone="exile", object_kind="card", phased_out=False,
                  face_down=False, zone_change_counter=1)
        host = NS(state=NS(cards={"c": card}))
        snap = dict(category="card", ref="r", object_id="c", zone="exile", zone_change_counter=1)
        query = TargetSlotQuery(("r",), {"r": snap})
        self.assertEqual([card], list(query.current(host)))
        card.face_down = True
        self.assertTrue(target_identity_matches_snapshot(host, "r", snap))
        self.assertEqual([], list(query.current(host)))
        for value in (True, "1", 1.9, None, 0):
            self.assertFalse(target_identity_matches_snapshot(host, "r", dict(snap, zone_change_counter=value)))
        self.assertTrue(target_identity_matches_snapshot(host, "r", {}))

    def test_stack(self):
        item = NS(ref="s", stack_id="a")
        host = NS(state=NS(stack=[item]))
        snapshot = dict(category="spell", ref="s", stack_id="a")
        query = TargetSlotQuery(("s",), {"s": snapshot})
        self.assertEqual([item], list(query.current(host)))
        item.stack_id = "b"
        self.assertEqual([], list(query.current(host)))
        self.assertFalse(target_identity_matches_snapshot(host, "s", snapshot))

    def test_paid_modes(self):
        modes = ("mode_1", "mode_1_repeat_2")
        for marker in (PAWPRINT_SELECTION_FIELD, REPEATABLE_MODE_SELECTION_FIELD):
            schema = {marker: True, "mode_count": 2, "min_modes": 2, "max_modes": 2,
                      "modes": {m: {"groups": [], "effects": [{"op": "life", "amount": 2}]} for m in modes}}
            self.assertEqual(2, len(mode_effects(schema, modes)))
            with self.assertRaises(ValueError):
                mode_effects(schema, modes[:1])
