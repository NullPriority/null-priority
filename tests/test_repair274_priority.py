import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from common import load_assets, make_rules_fixture_session
from quorune.errors import GameRuleError, StateInvariantError
from quorune.model import StackItem
from quorune.state_based_execution import OutcomeRoster
from quorune.trigger_processing import enqueue_trigger_batch
from quorune.turn_priority_owner import commit_confirmed_concession
from quorune.turn_step_owner import TURN_STEPS


class PriorityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.left, cls.right = load_assets()
        cls.addClassCleanup(cls.db.close)

    def setUp(self):
        self.engine = make_rules_fixture_session(
            self.db, self.left, self.right, players=3, seed=10604,
        ).engine
        self.state = self.engine.state
        self.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        self.engine._enter_step()
        self.owner = self.engine.turn_priority

    def test_direct(self):
        for action, fields in (("activate", {}), ("activate", {"mana_group_refs": ["X"]}),
                               ("play_land", {}), ("turn_face_up", {})):
            decision = SimpleNamespace(kind="priority", actors=["A"],
                                       responses={"A": {"action": action, **fields}})
            with self.subTest(action=action), patch.object(self.owner, "_dispatch_priority_action") as send:
                self.state.priority_player = None
                with self.assertRaises(GameRuleError):
                    self.owner.complete_priority(decision)
                send.assert_not_called()
                self.state.priority_player = "A"
                self.owner.complete_priority(decision)
                send.assert_called_once_with(decision, "A", fields, action)

    def test_pass(self):
        self.state.players["A"].mana_pool["U"] = 1
        stale = self.owner.prepare_priority_pass("A")
        self.state.players["B"].in_game = False
        start = self.state.event_sequence
        with self.assertRaises(StateInvariantError):
            self.owner.commit_priority_pass(stale)
        self.assertEqual(start, self.state.event_sequence)
        self.assertEqual([], self.state.priority_passes)
        self.owner.commit_priority_pass(self.owner.prepare_priority_pass("A"), automatic=True)
        self.assertEqual("C", self.state.priority_player)
        self.assertEqual(["A passed priority. Unspent mana: 1 U."],
                         [e.summary for e in self.state.events
                          if e.event_id > start and e.code == "priority.pass"])

    def test_repair274_priority_PriorityTests_placement(self):
        def item(ref, controller, kind="triggered_ability"):
            return StackItem(stack_id=self.engine._stable_runtime_id("stack", ref),
                             ref=ref, kind=kind, controller=controller,
                             label="Text " + ref, visibility=list(self.engine.seats))

        self.state.priority_player = None
        self.state.stack.append(item("S101", "A", "spell"))
        plan = self.owner.prepare_priority_grant("B", cleanup_frame=False)
        waiting = item("S102", "B")
        enqueue_trigger_batch(self.engine, [waiting, item("S103", "A")])
        waiting.controller = "C"
        waiting.label = "changed"
        with self.assertRaises(StateInvariantError):
            self.owner.commit_priority_grant(plan)
        self.assertIsNone(self.state.priority_player)
        self.owner.grant_priority("B")
        self.assertEqual("B", self.state.priority_player)
        self.assertEqual([("A", "Text S101"), ("A", "Text S103"), ("B", "Text S102")],
                         [(s.controller, s.label) for s in self.state.stack])

    def test_repair274_priority_PriorityTests_cleanup(self):
        plan = self.owner.prepare_priority_grant("B", cleanup_frame=True)
        with self.assertRaises(StateInvariantError):
            self.owner.commit_priority_grant(plan)
        self.assertEqual("A", self.state.priority_player)
        self.assertEqual(plan.priority_epoch - 1, self.state.priority_epoch)

    def test_repair274_priority_PriorityTests_departure(self):
        roster = OutcomeRoster(tuple("ABCD"), tuple("ABCD"),
                               (("A", "B"), ("C", "D")), frozenset("AC"))
        for seat, expected in (("A", ["A", "B"]), ("B", ["B"])):
            players = {s: SimpleNamespace(stats={"reversible_mana_activations": []})
                       for s in roster.active}
            host = SimpleNamespace(active_seats=roster.active, _eliminate_players=Mock(),
                                   state=SimpleNamespace(game_over=False, players=players,
                                                         priority_passes=["C"]))
            with patch.object(OutcomeRoster, "current", return_value=roster):
                commit_confirmed_concession(host, seat, {"confirm_concede": True})
            host._eliminate_players.assert_called_once_with(expected, reason="conceded")
            self.assertEqual([], host.state.priority_passes)
            self.assertEqual(expected, [s for s in players if not players[s].stats])
