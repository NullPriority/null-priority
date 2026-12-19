import unittest
from types import SimpleNamespace

from quorune.model import CardInstance, GameConfig, GameState, PlayerState
from quorune.permissions import CapabilityManager, PermissionDenied, decision_context_for_capability
from quorune.projection import StateProjector


class ControlledSeatTests(unittest.TestCase):
    def setUp(self):
        players = {s: PlayerState(s, s) for s in "ABC"}
        players["B"].stats["turn_controlled_by"] = "A"
        self.state = GameState("control", GameConfig(), players, {}, {}, {}, list(players), None, None)
        self.manager = CapabilityManager(self.state)

    def test_private(self):
        view = StateProjector(None, self.state)
        card = CardInstance("card", "C1", "oracle", "Private", "B", "B", "hand",
                               known_to=set(), revealed_to=set())
        event = SimpleNamespace(visibility=["B"])
        for seat in "ABC":
            self.assertEqual(view._card_visible(card, "pilot:" + seat), seat != "C")
            self.assertEqual(view._event_visible(event, "pilot:" + seat), seat != "C")
        card.zone = "outside"
        self.assertFalse(view._card_visible(card, "pilot:A"))
        self.assertTrue(view._card_visible(card, "pilot:B"))
        card.known_to.add("A")
        self.assertTrue(view._card_visible(card, "pilot:A"))

    def test_distinct(self):
        m = self.manager
        decision = m.issue(kind="semantic.choice", role="pilot", actors=["B", "A"],
                           allowed_actions=["choose"], simultaneous=True)
        own = m.capability_for("pilot:A", actor="A")
        other = m.capability_for("pilot:A", actor="B")
        self.assertNotEqual(own.token, other.token)
        m.record_response(m.authorize(token=own.token, principal="pilot:A", action="choose", payload={}))
        self.assertEqual(list(decision.responses), ["A"])
        m.reissue_pending()
        self.assertIsNone(m.capability_for("pilot:A", actor="A"))
        with self.assertRaises(PermissionDenied):
            m.authorize(token=other.token, principal="pilot:A", action="choose", payload={})
        other = m.capability_for("pilot:A", actor="B")
        m.record_response(m.authorize(token=other.token, principal="pilot:A", action="choose", payload={}))
        self.assertTrue(m.decision_complete())

    def test_directives(self):
        m = self.manager
        m.issue(kind="tournament", role="pilot", actors=["B"], allowed_actions=["choose"])
        self.assertIsNone(m.capability_for("pilot:A"))
        m.invalidate_current()
        m.issue(kind="semantic.target", role="pilot", actors=["B"], allowed_actions=["choose", "pass"])
        cap = m.capability_for("pilot:A")
        self.assertEqual(cap.allowed_actions, ["choose"])
        with self.assertRaises(PermissionDenied):
            m.authorize(token=cap.token, principal="pilot:A", action="pass", payload={})
        self.assertEqual(m.authorize(token=cap.token, principal="pilot:A", action="choose",
                                     payload={}).capability.actor, "B")

    def test_payer(self):
        m = self.manager
        decision = m.issue(kind="priority", role="pilot", actors=["B"],
                           allowed_actions=["cast", "tournament", "concede"],
                           payload_by_actor={"B": {"legal": {"actions": [
                               {"action": "cast"}, {"action": "tournament"}, {"action": "concede"}]}}})
        cap = m.capability_for("pilot:A")
        self.assertEqual(decision_context_for_capability(decision, cap)["legal"]["actions"],
                         [{"action": "cast"}])
        for field in ("payer", "actor"):
            with self.assertRaises(PermissionDenied):
                m.authorize(token=cap.token, principal="pilot:A", action="cast", payload={field: "A"})
        self.assertFalse(cap.consumed)
        command = m.authorize(token=cap.token, principal="pilot:A", action="cast", payload={"payer": "B"})
        self.assertEqual(command.capability.actor, "B")

    def test_expired_search(self):
        m = self.manager
        m.issue(kind="semantic.search", role="pilot", actors=["B"], allowed_actions=["choose"],
                continuation={"controlled_library_search": {}})
        self.assertFalse(list(m.pending_capabilities()))
        m.invalidate_current()
        m.issue(kind="semantic.search", role="pilot", actors=["B"], allowed_actions=["choose"])
        cap = m.capability_for("pilot:A")
        self.state.players["A"].in_game = False
        with self.assertRaises(PermissionDenied):
            m.authorize(token=cap.token, principal="pilot:A", action="choose", payload={})
        m.reissue_pending()
        self.assertEqual(m.capability_for("pilot:B").actor, "B")
