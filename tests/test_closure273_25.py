import unittest
from unittest.mock import patch

from quorune.model import DecisionGroup
from tests.test_schemes import BLANK, ONGOING, table


class SchemeBoundaryTests(unittest.TestCase):
    def test_repeat_motion_retains_source_and_delays_cleanup(self):
        host = table(ONGOING, BLANK)
        host.set_scheme_in_motion("A")
        face, = host.schemes.exposed
        host._stabilize()
        first = host.state.stack.pop()
        host.set_scheme_in_motion("A")
        before = host.schemes
        host.set_scheme_in_motion("A", source=face.source)
        self.assertEqual(host.schemes, before)
        host.abandon_scheme(face.source)
        host._stabilize()
        self.assertEqual(host.schemes.exposed, before.exposed[1:])
        second = host.state.stack.pop()
        self.assertEqual(second.source_object_id, first.source_object_id)
        self.assertNotEqual(second.stack_id, first.stack_id)
        self.assertNotIn("secret-", repr(second.to_dict()))
        host._stabilize()
        self.assertFalse(host.schemes.exposed)
        with self.assertRaises(ValueError):
            host.set_scheme_in_motion("A", source=face.source)

    def test_foreign_private_and_colliding_sources(self):
        host = table(BLANK, rumble=True)
        host.set_scheme_in_motion("A")
        face, = host.schemes.exposed
        before = host.schemes, host.state.to_dict()
        for actor, source in (("B", face.source), ("A", face.uid)):
            with self.assertRaises(ValueError):
                host.set_scheme_in_motion(actor, source=source)
        with patch.object(host, "_stable_runtime_id", return_value=face.uid):
            with self.assertRaisesRegex(ValueError, "collision"):
                host.set_scheme_in_motion("B")
        self.assertEqual((host.schemes, host.state.to_dict()), before)

    def test_suspended_choice_preserves_exposure(self):
        host = table(BLANK)
        host.set_scheme_in_motion("A")
        before = host.schemes
        host.state.pending_decision = DecisionGroup("D7", "priority", "pilot", ["A"], ["pass"])
        self.assertTrue(host._stabilize())
        self.assertEqual(host.schemes, before)
        host.state.pending_decision = None
        host._stabilize()
        self.assertFalse(host.schemes.exposed)
