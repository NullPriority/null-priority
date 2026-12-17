import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.mana_payment_continuations import execute_mana_choice_capable_priority_action
from quorune.model import GameConfig, GameState, PlayerState
from quorune.permissions import CapabilityManager
from quorune.projection import StateProjector
from quorune.semantic_runtime import action_permissions as visibility
from quorune.session import CommanderSession
from quorune.turn_priority_owner import TurnPriorityDecisionOwner


class IntegratedControl(unittest.TestCase):
    def setUp(self):
        seats = {s: PlayerState(s, s) for s in "ABC"}
        self.state = GameState("control", GameConfig(), seats, {}, {}, {}, list(seats), None, None)
        self.host = SimpleNamespace(state=self.state, active_seats=list(seats),
                                    permissions=CapabilityManager(self.state), transaction=nullcontext)
        self.library = seats["A"].zones["library"]
        self.library.extend(["first", "second"])
        for key in self.library:
            self.state.cards[key] = SimpleNamespace(logical_object_id=key)

    def test_controller_routes(self):
        self.state.players["B"].stats["turn_controlled_by"] = "A"
        manager = self.host.permissions
        view = StateProjector(None, self.state)
        session = SimpleNamespace(state=self.state, engine=self.host)
        manager.issue(kind="semantic.choice", role="pilot", actors=["B", "A"],
                      allowed_actions=["choose"], simultaneous=True,
                      payload_by_actor={s: {"legal": {"actions": [
                          {"id": "pick-" + s, "action": "choose"}]}} for s in "AB"})
        self.assertIsNone(view._decision("pilot:C"))
        for seat in "AB":
            shown = view._decision("pilot:A")
            self.assertEqual(shown["actor"], seat)
            self.assertEqual(shown["cap"], manager.capability_for("pilot:A", actor=seat).token)
            with self.assertRaises(ValueError):
                CommanderSession._expand_action_id(session, "pilot:A", {"action_id": "pick-C"})
            action, payload, _ = CommanderSession._expand_action_id(
                session, "pilot:A", {"action_id": "pick-" + seat})
            manager.record_response(manager.authorize(
                token=shown["cap"], principal="pilot:A", action=action, payload=payload))
        self.assertTrue(manager.decision_complete())
        self.assertIsNone(view._decision("pilot:A"))

    def test_special_completion(self):
        owner = TurnPriorityDecisionOwner(self.host)
        self.state.priority_player = "A"
        decision = SimpleNamespace(kind="priority", actors=["A"], responses={"A": {"action": "granted_special"}})
        public = visibility.LibraryTopVisibility.PUBLIC
        permission = SimpleNamespace(kind=visibility.ActionPermissionKind.LIBRARY_TOP_VISIBILITY, visibility=public)
        observed = []

        def stabilize():
            observed.append(visibility.library_top_visibility(self.host, "A", "B"))
            return True

        def commit(host, *, seat, response):
            self.library.pop()
            for viewer in "AB":
                self.assertIsNone(visibility.library_top_visibility(host, seat, viewer))
            owner.complete_special_action(seat)

        self.host._stabilize = stabilize
        with patch.object(visibility, "controller_action_permissions", return_value=[permission]), patch(
                "quorune.rules.action_catalog.commit_granted_special", commit):
            owner.complete_priority(decision)
            self.assertEqual(observed, [public])

    def test_rejected_resume(self):
        def reject(seat, payload):
            self.library.pop()
            self.assertIsNone(visibility.library_top_visibility(self.host, seat, seat))
            raise GameRuleError("cancel")

        self.host._activate = reject
        with patch.object(visibility, "controller_action_permissions", return_value=[]) as query:
            with self.assertRaisesRegex(GameRuleError, "cancel"):
                execute_mana_choice_capable_priority_action(
                    self.host, seat="A", action="activate", response={}, payment_id="resume", trusted_resume=True)
            query.assert_not_called()
            visibility.library_top_visibility(self.host, "A", "A")
            query.assert_called_once()
