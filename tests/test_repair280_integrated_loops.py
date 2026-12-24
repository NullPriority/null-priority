import unittest
from types import SimpleNamespace as Record
from unittest.mock import patch

from quorune.trigger_targeting import _damage_controllers


class ReciprocalTests(unittest.TestCase):
    def setUp(self):
        self.state = Record(
            stack=[Record()],
            cards={"x": Record(zone="battlefield", logical_object_id="x1", controller="A"),
                   "y": Record(zone="battlefield", logical_object_id="y1", controller="B")},
            delayed_triggers=[Record(active=True, controller="C"),
                              Record(active=True, controller="D"),
                              Record(active=False, controller="E")],
        )

    def test_extra_observer_declines(self):
        self.state.delayed_triggers[-1].active = True
        self.assertIsNone(_damage_controllers(self.state))

    def test_frame_and_incarnations(self):
        with patch("quorune.rules.received_damage_loop._watch_pair",
                   return_value=({"x": "x1", "y": "y1"}, 1)) as proof:
            self.assertEqual(("A", "B", "C", "D"), _damage_controllers(self.state))
            proof.assert_called_once_with(self.state, self.state.stack[0])
            self.state.cards["y"].logical_object_id = "y2"
            self.assertIsNone(_damage_controllers(self.state))
