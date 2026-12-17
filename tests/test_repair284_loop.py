import unittest
from unittest.mock import patch

import test_loop_shortcut as loops
from quorune.loop_shortcut import LoopIntervention
from quorune.record import authoritative_state_hash


class BallotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        loops.LoopShortcutTests.setUpClass()
        cls.addClassCleanup(loops.LoopShortcutTests.tearDownClass)

    def setUp(self):
        self.game, self.owner, _, _ = loops.LoopShortcutTests().demonstrated_loop()
        self.key = {"id": self.owner.view(self.game, "pilot:A")["id"]}
        self.offer = self.owner.respond(self.game, "pilot:A", {**self.key, "repeat_count": 3})
        self.before = authoritative_state_hash(self.game.state)

    def test_boundary_refusal(self):
        self.owner.respond(self.game, "pilot:B", {**self.key, "pass_repeats": 0, "hold_step": "damage"})
        self.owner.respond(self.game, "pilot:C", {**self.key, "pass_repeats": 0})
        with patch("quorune.loop_consent.execute_loop_prefix") as dispatch:
            self.owner.execute_approved(self.game, self.offer, {})
            dispatch.assert_not_called()
        self.assertEqual(("finished", ("C",)), (self.offer.stage, self.offer.held))
        self.assertEqual(self.before, authoritative_state_hash(self.game.state))

    def test_explicit_hold(self):
        with self.assertRaises(ValueError):
            self.owner.respond(self.game, "pilot:B", {**self.key, "pass_repeats": 1, "hold_after": True},
                               intervention=LoopIntervention("absent", None))
        self.assertEqual({}, self.offer.responses)
        self.owner.respond(self.game, "pilot:B", {**self.key, "pass_repeats": 1, "hold_after": True})
        with self.assertRaises(ValueError):
            self.owner.execute(self.game, self.offer, {})
        self.assertEqual(self.before, authoritative_state_hash(self.game.state))
        for seat in "CD":
            self.owner.respond(self.game, "pilot:" + seat, {**self.key, "pass_repeats": 3})
        self.owner.execute_approved(self.game, self.offer, {})
        self.assertEqual((1, ("B",)), (self.offer.completed_repeats, self.offer.held))
