import unittest
from copy import copy
from unittest.mock import patch

import test_combat_phase_rules as combat
from quorune import tap_state
from quorune.record import authoritative_state_hash


class TapOccurrenceTests(unittest.TestCase):
    make_session = combat.CombatPhaseRuleTests.make_session

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = combat.load_assets()
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        self.engine = self.make_session(273603, players=4).engine
        self.engine.state.tap_state_event_version = 1
        self.card = combat.CombatPhaseRuleTests.token(self.engine, "A", "Observer", haste=True)

    def test_persistence_and_rollback(self):
        with patch.object(tap_state, "dispatch_tap_state_occurrence",
                          wraps=tap_state.dispatch_tap_state_occurrence) as publish:
            for direction, rollback in ((False, False), (True, False), (True, False),
                                        (False, True), (True, False), (False, False)):
                tap_state.set_permanent_tapped(self.engine, self.card.ref, actor="A",
                                               tapped=direction, revert=rollback, reason="test")
            self.assertEqual([True, True, False], [c.kwargs["tapped"] for c in publish.call_args_list])

    def test_batch_preflight_and_duplicate(self):
        self.card.tapped = True
        stale = copy(self.card)
        before = authoritative_state_hash(self.engine.state)
        with patch.object(tap_state, "dispatch_tap_state_occurrence",
                          wraps=tap_state.dispatch_tap_state_occurrence) as publish:
            for cards, direction in (((self.card, stale), True), ((self.card,), False),
                                     ((self.card,), 1)):
                with self.assertRaises(tap_state.TapStateError):
                    tap_state.dispatch_tap_state_members(self.engine, iter(cards),
                                                         tapped=direction, reason="test")
                self.assertEqual(before, authoritative_state_hash(self.engine.state))
            publish.assert_not_called()
            tap_state.dispatch_tap_state_members(self.engine, iter((self.card, self.card)),
                                                 tapped=True, reason="test")
            publish.assert_called_once()
