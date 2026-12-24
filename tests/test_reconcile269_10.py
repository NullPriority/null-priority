from types import SimpleNamespace
import unittest

from quorune.errors import GameRuleError
from quorune.rules.face_characteristic_values import (
    current_face_mana_value,
    printed_face_mana_value,
)


class FaceCostTests(unittest.TestCase):
    def test_selected_face_and_transform_source(self):
        front = dict(name="Front", mana_cost="{HW}{X}{2/W}{G/P}", cmc=None)
        back = dict(name="Back", mana_cost="{HU}{HR}")
        for layout, expected in (("transform", 3.5), ("modal_dfc", 1.0)):
            record = SimpleNamespace(layout=layout, faces=(front, back))
            for _ in range(2):
                self.assertEqual(expected, current_face_mana_value(record, back))
                self.assertEqual(3.5, current_face_mana_value(record, front))
        self.assertEqual(0, printed_face_mana_value(dict(front, cmc=0, mana_value=7)))
        self.assertEqual(7, printed_face_mana_value(dict(front, mana_value=7)))

    def test_invalid_face_cost_cannot_be_partially_valued(self):
        for cost in ("{HW} trailing", "{U} // {R}", "{HZ}", False, []):
            with self.subTest(cost=cost), self.assertRaises(GameRuleError):
                printed_face_mana_value(dict(mana_cost=cost))
