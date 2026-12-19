"""CR 104.3a. An authenticated seat leaves independently of another pilot's response."""

import unittest
from unittest.mock import patch

from common import load_assets, make_rules_fixture_session
from quorune.engine import GameRuleError, TURN_STEPS
from quorune.record import _apply_replay_commands, authoritative_state_hash


class IndependentConcessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.assets[0].close()

    def window(self, *, cleanup=False, controlled=False, players=3):
        session = make_rules_fixture_session(*self.assets, players=players, seed=10403)
        engine = session.engine
        if controlled:
            engine.state.players["A"].stats["turn_controlled_by"] = "B"
        if cleanup:
            engine.draw("A", 1, private=True)
        step = ("ending", "cleanup") if cleanup else ("precombat_main", "main")
        engine.state.phase_index = TURN_STEPS.index(step)
        engine._enter_step()
        engine.pump()
        self.assertEqual("cleanup.discard" if cleanup else "priority", session.state.pending_decision.kind)
        return session

    @staticmethod
    def leave(session):
        return {"action": "concede_self", "confirm_concede": True,
                "decision_id": session.state.pending_decision.decision_id}

    def test_controller_leaves_and_priority_reverts_to_controlled_seat(self):
        session = self.window(controlled=True)
        manager = session.engine.permissions
        previous = manager.capability_for("pilot:B")
        self.assertEqual("A", previous.actor)
        result = session.act("pilot:B", self.leave(session))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["A", "C"], session.engine.active_seats)
        self.assertEqual("B", session.commands[-1]["actor"])
        self.assertEqual("A", session.state.priority_player)
        self.assertIsNone(manager.capability_for("pilot:B"))
        self.assertIn("pass", manager.capability_for("pilot:A").allowed_actions)
        self.assertTrue(session.act("pilot:A", {"a": "pass"}).ok)
        self.assertEqual("C", session.state.priority_player)

    def test_private_discard_resumes_and_replays_without_leaking_the_prompt(self):
        from copy import deepcopy
        from quorune.engine import CommanderEngine
        from quorune.model import GameState

        session = self.window(cleanup=True)
        initial_state = deepcopy(session.state.to_dict())
        original = session.state.pending_decision
        ref = original.payload_by_actor["A"]["hand"][0]["id"]
        previous = session.engine.permissions.capability_for("pilot:A")
        self.assertIsNone(session.engine.permissions.capability_for("pilot:C"))
        result = session.act("pilot:C", self.leave(session))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(original.decision_id, session.state.pending_decision.decision_id)
        self.assertNotEqual(previous.token, session.engine.permissions.capability_for("pilot:A").token)
        self.assertEqual({}, session.decisions[-1]["decision_context"])
        self.assertEqual([{"id": "concede_self", "action": "concede_self"}],
                         session.decisions[-1]["legal_alternatives"])
        self.assertIsNone(session.commands[-1]["continuation"])
        self.assertNotIn("hand", session.commands[-1]["payload"])
        self.assertFalse(session.act("pilot:C", self.leave(session)).ok)
        result = session.act("pilot:A", {"action": "discard", "cards": [ref]})
        self.assertTrue(result.ok, result.summary)
        replay_engine = CommanderEngine(
            session.engine.card_db, GameState.from_dict(deepcopy(initial_state)), session.engine.semantics,
        )
        replay_engine.permissions.reissue_pending()
        count, digest = _apply_replay_commands(
            replay_engine, session.commands, replay_engine.semantics,
            verify=True, capability_profile=replay_engine.state.config.review_profile,
            require_runtime_provenance=True,
        )
        self.assertEqual(2, count)
        self.assertEqual(authoritative_state_hash(session.state), digest)

    def test_forged_scope_and_unconfirmed_or_stale_requests_are_atomic(self):
        session = self.window()
        request = self.leave(session)
        before = authoritative_state_hash(session.state)
        for principal, fields in (
            ("pilot:B", {"actor": "A"}), ("pilot:B", {"confirm_concede": 1}),
            ("pilot:B", {"decision_id": "old"}), ("pilot:B", {"automatic": True}),
            ("admin", {}), ("pilot:unknown", {}), ("pilot:A", {}),
        ):
            self.assertFalse(session.act(principal, {**request, **fields}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(session.commands)
        self.assertFalse(session.decisions)

    def test_failed_regrant_rolls_back_departure_and_response_event(self):
        session = self.window()
        before = authoritative_state_hash(session.state)
        with patch.object(session.engine, "_stabilize", side_effect=GameRuleError("interrupted")):
            self.assertFalse(session.act("pilot:C", self.leave(session)).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertIsNotNone(session.engine.permissions.capability_for("pilot:A"))
        self.assertFalse(session.commands)
        self.assertFalse(session.decisions)

    def test_last_opponent_leaves_during_cleanup_and_retires_prompt(self):
        session = self.window(cleanup=True, players=2)
        result = session.act("pilot:B", self.leave(session))
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.state.game_over)
        self.assertIsNone(session.state.pending_decision)
        self.assertEqual([], session.pending_principals())
        self.assertEqual("complete", session.record_status)

    def test_controlled_discard_actor_can_leave_without_answering(self):
        session = self.window(cleanup=True, controlled=True)
        self.assertEqual(["pilot:B"], session.pending_principals())
        old = session.state.pending_decision.decision_id
        result = session.act("pilot:A", self.leave(session))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["B", "C"], session.engine.active_seats)
        self.assertNotIn("pilot:A", session.pending_principals())
        self.assertNotEqual(old, session.state.pending_decision.decision_id)
        self.assertEqual({}, session.decisions[-1]["decision_context"])

    def test_replay_rejects_changed_departing_actor_before_mutation(self):
        from copy import deepcopy
        from quorune.engine import CommanderEngine
        from quorune.model import GameState

        session = self.window()
        initial_state = deepcopy(session.state.to_dict())
        self.assertTrue(session.act("pilot:C", self.leave(session)).ok)
        forged = {**session.commands[-1], "actor": "A"}
        replay_engine = CommanderEngine(
            session.engine.card_db, GameState.from_dict(deepcopy(initial_state)), session.engine.semantics,
        )
        replay_engine.permissions.reissue_pending()
        before = authoritative_state_hash(replay_engine.state)
        with self.assertRaisesRegex(ValueError, "Malformed self-concession"):
            _apply_replay_commands(
                replay_engine, [forged], replay_engine.semantics, verify=True,
                capability_profile=replay_engine.state.config.review_profile,
                require_runtime_provenance=True,
            )
        self.assertEqual(before, authoritative_state_hash(replay_engine.state))

    def test_departing_controller_cannot_answer_protected_cleanup(self):
        session = self.window(cleanup=True, controlled=True)
        previous = session.engine.permissions.capability_for("pilot:B")
        self.assertEqual("A", previous.actor)
        result = session.act("pilot:B", self.leave(session))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["pilot:A"], session.pending_principals())
        self.assertEqual({}, session.decisions[-1]["decision_context"])
        self.assertFalse(session.state.pending_decision.responses)
        before = authoritative_state_hash(session.state)
        result = session.engine.try_submit(
            token=previous.token, principal="pilot:B", action="discard", payload={"cards": []},
        )
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_old_window_cannot_be_used_after_priority_pass(self):
        session = self.window()
        stale = self.leave(session)
        self.assertTrue(session.act("pilot:A", {"a": "pass"}).ok)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:C", stale).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(1, len(session.commands))
        self.assertEqual("B", session.state.priority_player)
