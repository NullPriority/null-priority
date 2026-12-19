import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from tests import test_repair276_priority as teams
from tests import test_main_action_order as main
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError, StateInvariantError


class Priority(unittest.TestCase):
    def setUp(self):
        self.f = teams.TeamPriorityTests()
        self.f.setUp()
        self.state = self.f.state
        self.state.turn_sequence = 4

    def test_repair290_priority_Priority_retention(self):
        host = self.f.host
        host._stabilize = Mock(return_value=True)
        self.f.owner.complete_special_action("A")
        self.assertIsNone(self.state.priority_player)
        self.state.pending_trigger_batches.append(object())
        host._stabilize.return_value = False
        with self.assertRaises(StateInvariantError):
            self.f.owner.complete_special_action("A")
        self.state.pending_trigger_batches.clear()
        self.state.pending_decision = object()
        with self.assertRaises(StateInvariantError):
            self.f.owner.complete_special_action("A")
        self.state.pending_decision = None
        self.f.owner.complete_special_action("A")
        self.assertEqual(("A", 3), (self.state.priority_player, self.state.priority_epoch))

    def test_repair290_priority_Priority_concession(self):
        f = self.f
        decision = f.owner.issue_priority("A")
        f.submit("A")
        cap = f.permissions.concession_capability("pilot:A", decision.decision_id)
        self.state.revision += 1
        response = {"decision_id": decision.decision_id, "confirm_concede": True}
        self.state.turn_sequence += 1
        with self.assertRaises(GameRuleError):
            f.owner.concede_out_of_turn(cap, response, finish_cleanup=Mock())
        self.assertFalse(cap.consumed)
        self.assertIs(self.state.pending_decision, decision)
        self.state.turn_sequence -= 1
        f.owner.grant_priority = Mock()
        with patch("quorune.turn_priority_owner.commit_confirmed_concession",
                   side_effect=lambda host, seat, response: host.active_seats.remove(seat)):
            f.owner.concede_out_of_turn(cap, response, finish_cleanup=Mock())
        self.assertTrue(cap.consumed)
        f.owner.grant_priority.assert_called_once_with("B")

    def test_repair290_priority_Priority_faces(self):
        faces = CommanderEngine._land_play_faces
        record = NS(layout="normal", is_land=True, faces=[], name="Ridge",
                    oracle_text="You can't play Ridge.")
        self.assertEqual([], faces(record))
        record.oracle_text = "You can't play other lands."
        self.assertEqual([None], faces(record))
        record.layout = "modal_dfc"
        record.faces = [dict(name="Ridge", type_line="Land", oracle_text="You can't play this land."),
                        dict(name="Valley", type_line="Land", oracle_text="")]
        self.assertEqual([record.faces[1]], faces(record))

    def test_final_motion(self):
        host = main.SupplementTests().table()
        state = host.state
        for source in host.main_action_setup.variant.command[0].deck[:-1]:
            card = state.cards[source.uid]
            card.face_down = False
            card.known_to = list(state.players)
            card.revealed_to = list(state.players)
        for final in (True, False):
            plan = main.MainActionPlan("A", state.turn_sequence, state.phase_index, host.main_action_setup)
            waiting = plan.begin(host, (), resume=False)
            cursor = next(row for row in state.annotations if row.get("stage") == "lore")
            saved = dict(cursor)
            cursor.update(motion=not final, scheme=None if final else "stale")
            before = list(host.logs)
            with self.assertRaises(ValueError):
                plan.begin(host, waiting, resume=True)
            with self.assertRaises(ValueError):
                plan.finish(host, waiting)
            self.assertEqual(before, host.logs)
            cursor.update(saved)
            plan.finish(host, waiting)
            state.turn_sequence += 1
        self.assertEqual(["scheme.motion", "die.roll", "die.roll"], [row[1] for row in host.logs])
