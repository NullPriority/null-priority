"""Synthetic native records only. No admission, agent tools or live session reads."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from policy import resolve
from runtime import capabilities, codex_events, context, transition


AGENT = "ab111111-1111-4111-8111-111111111111"
BASE = dict(key="one", lane="author-1", role="author")
REQUEST = dict(BASE, kind="spawn_requested", at="2026-01-01T00:00:00Z",
               parent_id="parent", agent_path="/root/test", requested_model="M", requested_effort="E")
ADMIT = dict(BASE, kind="admitted", at="2026-01-01T00:00:04Z", agent_id=AGENT,
             observation_source="spawn_agent")
START = dict(ADMIT, kind="started", at="2026-01-01T00:00:01Z", invocation_id="i",
             observation_source="rollout", model="M", effort="E")


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.assertTrue(transition(self.state, REQUEST))

    def test_native_identity_and_atomic_replay(self):
        transition(self.state, ADMIT)
        for change in (dict(lane="other"), dict(agent_id="other"), dict(at="2025-01-01T00:00:00Z"),
                       dict(effort="other"), dict(observation_source="send_message"),
                       dict(invocation_id=""), dict(at="2026-01-01T00:00:01")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                transition(self.state, {**START, **change})
            self.assertEqual("admitted", self.state["kind"])
        self.assertTrue(transition(self.state, START))
        for kind in ("working", "waiting", "blocked", "working", "checkpoint"):
            transition(self.state, dict(START, kind=kind, reason="dependency" if kind == "blocked" else kind))
        self.assertFalse(transition(self.state, START))
        self.assertEqual("checkpoint", self.state["kind"])
        with self.assertRaises(ValueError):
            transition(self.state, dict(START, kind="completed", invocation_id="other"))
        transition(self.state, dict(START, kind="completed"))
        transition(self.state, dict(BASE, kind="released", at=ADMIT["at"]))
        with self.assertRaises(ValueError):
            transition(self.state, dict(START, kind="continued"))

    def test_uncertain_is_neither_admitted_nor_released(self):
        transition(self.state, dict(BASE, kind="uncertain", at=START["at"], reason="no response"))
        for kind in ("started", "released", "continued"):
            with self.assertRaises(ValueError):
                transition(self.state, dict(START, kind=kind))
        transition(self.state, dict(ADMIT, kind="rejected", reason="native limit"))
        self.assertNotIn("started_at", self.state)
        self.assertEqual("native limit", self.state["reason"])

    def test_context_and_capabilities(self):
        policy = resolve({}, dict(effective_window=272000, auto_compaction_limit=180000))
        self.assertIsNone(capabilities()["limits"])
        self.assertFalse(capabilities("unknown")["continue"])
        usage = dict(last_request={"input_tokens": 50000}, cumulative={"input_tokens": 900000})
        result = context(usage, policy)
        self.assertIsNone(result["occupancy"])
        self.assertFalse(result["rotate"])
        self.assertTrue(result["reassess_at_checkpoint"])
        self.assertEqual(164000, result["soft_limit"])
        self.assertEqual(140000, context(dict(usage, effective_window=200000), policy)["soft_limit"])
        self.assertTrue(context(dict(usage, occupancy=164000), policy)["rotate"])
        self.assertTrue(context(dict(usage, occupancy=1, elapsed_seconds=1200), policy)["reassess_at_checkpoint"])
        with self.assertRaises(ValueError):
            context({"occupancy": True}, policy)


class RolloutTests(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, CODEX_HOME=home))
        self.path = Path(home) / "sessions/2025/12/31" / f"rollout-test-{AGENT}.jsonl"
        self.path.parent.mkdir(parents=True)
        self.state = {}
        transition(self.state, REQUEST)
        spawn = dict(parent_thread_id="parent", agent_path="/root/test")
        self.add("session_meta", 1, id=AGENT, source=dict(subagent=dict(thread_spawn=spawn)))

    def add(self, record, seconds, **data):
        row = dict(type=record, payload=data, timestamp=f"2026-01-01T00:00:{seconds:02d}Z")
        with self.path.open("ab") as stream:
            stream.write(json.dumps(row).encode() + b"\n")

    def start(self, turn="i", at=2):
        self.add("event_msg", at, type="task_started", turn_id=turn, model_context_window=272000)
        self.add("turn_context", at, turn_id=turn, model="M", effort="E")

    def events(self):
        return codex_events(self.state, None, "parent")

    def test_missing_response_recovers_only_native_turn(self):
        transition(self.state, dict(BASE, kind="uncertain", at=ADMIT["at"], reason="unknown"))
        self.add("event_msg", 1, type="agent_message", message="not evidence")
        self.assertEqual([], self.events())
        self.start()
        events = self.events()
        self.assertEqual(["admitted", "started"], [e["kind"] for e in events])
        for row in events:
            transition(self.state, row)
        self.add("token_usage_record", 3, turn_id="i", thread_id=AGENT, model="M",
                 usage={"input_tokens": 18}, thread_token_usage={"input_tokens": 600000})
        self.add("event_msg", 5, type="task_complete", turn_id="i", last_agent_message="private")
        with self.path.open("ab") as stream:
            stream.write(b'{"timestamp":')
        start, end = self.events()
        self.assertFalse(transition(self.state, start))
        self.assertTrue(transition(self.state, end))
        self.assertEqual({"input_tokens": 600000}, self.state["usage"]["cumulative"])
        self.assertNotIn("private", json.dumps(self.state))

    def test_duplicate_child_paths_require_reconciliation_even_with_a_guessed_id(self):
        self.start()
        other = AGENT.replace("ab", "cd")
        second = self.path.with_name(f"rollout-other-{other}.jsonl")
        second.write_bytes(self.path.read_bytes().replace(AGENT.encode(), other.encode()))
        for candidate in (None, AGENT, other):
            with self.assertRaisesRegex(ValueError, "ambiguous native spawn"):
                codex_events(self.state, candidate, "parent")

    def test_parent_path_and_usage(self):
        transition(self.state, ADMIT)
        self.start()
        for field in ("parent_id", "agent_path"):
            with self.assertRaises(ValueError):
                codex_events({**self.state, field: "wrong"}, AGENT, "parent")
        self.add("token_usage_record", 3, turn_id="i", thread_id="other", model="M")
        with self.assertRaises(ValueError):
            self.events()

    def test_continuation_binds_only_new_start(self):
        self.start()
        self.add("event_msg", 3, type="task_complete", turn_id="i")
        self.start("second", at=5)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.events()
        self.state = {}
        transition(self.state, dict(REQUEST, kind="continued", at=ADMIT["at"], key="two",
                                    agent_id=AGENT, predecessor="one"))
        self.add("event_msg", 6, type="turn_aborted", turn_id="second")
        for row in self.events():
            transition(self.state, row)
        self.assertEqual("second", self.state["invocation_id"])
        self.assertTrue(self.state["ended"])
