import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import load_assets, make_rules_fixture_session
from quorune.errors import GameRuleError, StateInvariantError
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.turn_priority_owner import commit_confirmed_concession
from quorune.turn_step_owner import TURN_STEPS


class PriorityPoolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def session(self):
        session = make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=3, seed=10604,
        )
        engine = session.engine
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine._enter_step()
        return session

    def test_public_final_pass_precedes_cleanup_and_replays(self):
        session = self.session()
        state = session.state
        state.players["A"].mana_pool["U"] = 1
        state.players["C"].mana_pool.update(G=2, U=1)
        session.engine.pump()
        session.initial_checkpoint = checkpoint_envelope(state)
        start = state.event_sequence
        for seat in "ABC":
            result = session.act(f"pilot:{seat}", {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        events = [event for event in session.state.events if event.event_id > start]
        passes = [event for event in events if event.code == "priority.pass"]
        self.assertEqual([
            ("A", "A passed priority. Unspent mana: 1 U.", 1),
            ("B", "B passed priority.", 0),
            ("C", "C passed priority. Unspent mana: 1 U, 2 G.", 1),
        ], [(event.actor, event.summary, event.importance) for event in passes])
        self.assertLess(
            passes[-1].event_id,
            next(event.event_id for event in events if event.code == "mana.empty"),
        )
        self.assertFalse(any(session.state.players["C"].mana_pool.values()))
        for event in passes:
            self.assertTrue({"A", "B", "C", "spectator"}.issubset(event.visibility))
            self.assertFalse(event.details)
            self.assertFalse(event.changed_objects)
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory) / "public-pool"
            session.save(record)
            replay = replay_record(record, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(3, replay["commands"])

    def test_automatic_pass_skips_departed_seat_and_only_logs_nonempty_pool(self):
        engine = self.session().engine
        engine.state.players["B"].in_game = False
        pool = engine.state.players["A"].mana_pool
        pool.update(G=2, U=1)
        start = engine.state.event_sequence
        engine.turn_priority.pass_priority("A", automatic=True)
        self.assertEqual("C", engine.state.priority_player)
        self.assertEqual(["A"], engine.state.priority_passes)
        self.assertEqual((1, 2), (pool["U"], pool["G"]))
        engine.turn_priority.pass_priority("C", automatic=True)
        self.assertEqual(
            ["A passed priority. Unspent mana: 1 U, 2 G."],
            [event.summary for event in engine.state.events
             if event.event_id > start and event.code == "priority.pass"],
        )

    def test_wrong_actor_and_stale_plan_publish_nothing(self):
        engine = self.session().engine
        owner = engine.turn_priority
        engine.state.players["B"].mana_pool["B"] = 2
        plan = owner.prepare_priority_pass("A")
        start = engine.state.event_sequence
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            owner.pass_priority("B")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        owner.pass_priority("A", automatic=True)
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(StateInvariantError):
            owner.commit_priority_pass(plan)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(start, engine.state.event_sequence)

    def test_rejected_departure_preserves_undo_and_passes(self):
        engine = self.session().engine
        engine.turn_priority.pass_priority("A")
        stats = engine.state.players["B"].stats
        stats["reversible_mana_activations"] = []
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "explicit confirmation"):
            commit_confirmed_concession(engine, "B", {"confirm_concede": 1})
        self.assertIn("reversible_mana_activations", stats)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with self.assertRaisesRegex(GameRuleError, "current participant"):
            commit_confirmed_concession(engine, "unknown", {"confirm_concede": True})
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_failed_step_rolls_back_automatic_announcement(self):
        engine = self.session().engine
        owner = engine.turn_priority
        owner.pass_priority("A", automatic=True)
        owner.pass_priority("B", automatic=True)
        engine.state.players["C"].mana_pool["C"] = 3
        before = authoritative_state_hash(engine.state)
        history = [event.to_dict() for event in engine.state.events]

        def fail_step():
            self.assertIsNone(engine.state.priority_player)
            self.assertEqual("C passed priority. Unspent mana: 3 C.", engine.state.events[-1].summary)
            raise GameRuleError("step rejected")

        with patch.object(engine, "_advance_step", side_effect=fail_step):
            with self.assertRaisesRegex(GameRuleError, "step rejected"), engine.transaction():
                owner.pass_priority("C", automatic=True)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(history, [event.to_dict() for event in engine.state.events])
        self.assertEqual("C", engine.state.priority_player)
        self.assertEqual(["A", "B"], engine.state.priority_passes)
