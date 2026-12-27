"""Isolated dispatcher tests using synthetic events and temporary journals."""
import unittest
from tempfile import TemporaryDirectory

from dispatch import Dispatcher
from journal import Journal
from policy import resolve


BASE, SEALED = "a" * 40, "b" * 40
NOW = "2026-01-01T00:00:00Z"


def portfolio(name="a", count=1):
    steps = [dict(ids=[f"id-{name}-{i}"], writes=[f"rules/{name}-{i}.py"]) for i in range(count)]
    return dict(source=BASE, id=name, owner=name, route="common", priority=1, checkpoints=steps)


def event(action, kind, **extra):
    fields = {k: action[k] for k in ("key", "lane", "role")}
    operation = "spawn_agent" if action["kind"] == "spawn" else "followup_task"
    return dict(fields, kind=kind, at=NOW, observation_source=operation, **extra)


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.reset_dispatcher()

    def reset_dispatcher(self):
        self.db = Journal(self.enterContext(TemporaryDirectory()))
        self.d = Dispatcher(self.db, resolve({}, {"native_limit": 16}))
        self.obs = dict(controller="lease", parent_id="root", can_continue=True, host="green",
                        queues={"default": dict(ready=0, integration=0, successor=0)})

    def tick(self, *jobs, **obs):
        return self.d.tick(jobs, {**self.obs, **obs}, NOW)

    def completed(self, size=2, **extra):
        first, = self.tick(portfolio(count=size))
        self.d.observe(event(first, "admitted", agent_id="native"))
        identity = dict(agent_id="native", invocation_id="one", observation_source="rollout")
        self.d.observe({**event(first, "started", model="worker", effort="high"), **identity})
        self.d.observe({**event(first, "completed"), **identity, **extra})
        seal = dict(key=first["key"], index=0, source=BASE, commit=SEALED,
                    handoff="handoff", ack="ack", unresolved=[])
        self.obs["sources"] = {first["key"]: SEALED}
        self.assertEqual([], self.tick())  # no hub acknowledgement yet
        self.d.acknowledge(first["key"], seal)
        return first, seal

    def test_new_compatible_portfolio_reuses_released_lane_with_fresh_claim(self):
        prior, seal = self.completed(1)
        self.d.observe(event(prior, "released", receipt=seal))
        replacement, = self.tick(portfolio("b"))
        self.assertEqual("continue", replacement["kind"])
        self.assertEqual(prior["lane"], replacement["lane"])
        self.assertEqual(prior["key"], replacement["predecessor"])
        self.assertNotEqual(prior["lease_key"], replacement["lease_key"])

    def test_rejected_continuation_preserves_seal_and_retries_in_new_session(self):
        first, seal = self.completed()
        resume, = self.tick()
        self.assertEqual("continue", resume["kind"])
        self.d.observe(event(resume, "rejected", reason="thread unavailable"))
        self.assertEqual([], self.tick())
        for stale in ({}, {"key": first["key"], "rejected": "old"}):
            with self.assertRaisesRegex(ValueError, "verified pre-start"):
                self.d.observe(event(resume, "released", receipt=stale))
            self.assertEqual([], self.tick())
        self.d.observe(event(resume, "released", receipt={"key": resume["key"], "rejected": "ref"}))
        fresh, = self.tick()
        self.assertEqual("spawn", fresh["kind"])
        self.assertEqual(first["key"], fresh["lease_key"])
        self.assertEqual(1, fresh["index"])
        self.assertEqual([seal], self.db.read()["leases"]["claims"][first["key"]]["seals"])

    def test_live_tick_checks_exact_approval_and_new_holds_before_advancing(self):
        first, seal = self.completed()
        key = first["key"]
        before = self.db.read()["leases"]
        self.obs.update(live=True, sources={key: "c" * 40}, verified_predecessors={key: SEALED})
        for approval in ({}, {"a": 0}, {"a": True}, {"a": [0, 2]}):
            self.assertEqual([], self.tick(admissible=approval, held_ids=[]))
        self.assertEqual([], self.tick(admissible={"a": 1}))
        for proof in ({}, {key: BASE}):
            self.assertEqual([], self.tick(admissible={"a": 1}, held_ids=[], verified_predecessors=proof))
        self.assertEqual(before, self.db.read()["leases"])
        unrelated, = self.tick(portfolio("b"), admissible={"a": 1, "b": 0}, held_ids=["ID-A-1"])
        self.assertEqual("b", unrelated["portfolio"])
        self.assertEqual(before["claims"][key], self.db.read()["leases"]["claims"][key])
        resumed, = self.tick(admissible={"a": [1]}, held_ids=["id-a-0"])
        self.assertEqual(("c" * 40, 1, key), (resumed["source"], resumed["index"], resumed["lease_key"]))
        self.assertEqual([seal], self.db.read()["leases"]["claims"][key]["seals"])

    def test_live_initial_request_fails_closed_and_rejection_stays_reserved(self):
        self.obs.update(live=True, held_ids=[])
        self.assertEqual([], self.tick(portfolio()))
        self.assertEqual([], self.tick(portfolio(), admissible={"a": 0}, held_ids=["id-a-0"]))
        self.obs["admissible"] = {"a": 0}
        first, = self.tick(portfolio())
        self.d.observe(event(first, "rejected", reason="no admission"))
        with self.assertRaises(ValueError):
            self.d.observe(event(first, "released"))
        self.assertEqual([], self.tick(portfolio()))
        self.assertIn(first["key"], self.db.read()["leases"]["claims"])

    def test_ended_or_unavailable_or_rotated_requires_new_session(self):
        for completed, obs in (({"ended": True}, {}), ({}, {"can_continue": False}),
                               ({"usage": {"occupancy": 500000}}, {}),
                               ({}, {"parent_id": "other"}), ({}, {"requested_effort": "medium"})):
            with self.subTest(completed=completed, obs=obs):
                self.reset_dispatcher()
                first, _ = self.completed(**completed)
                fresh, = self.tick(**obs)
                self.assertEqual("spawn", fresh["kind"])
                self.assertEqual(first["key"], fresh["lease_key"])
                self.assertNotIn("agent_id", fresh)

    def test_poll_timeout_fences_only_affected_claim(self):
        def send(action):
            self.assertIn(action["key"], self.db.read()["requests"])
            raise TimeoutError

        first, = self.d.poll(lambda timeout: ([portfolio()], self.obs, []), send, lambda: NOW)
        self.assertEqual("uncertain", self.db.read()["requests"][first["key"]]["runtime"]["kind"])
        independent, = self.tick(portfolio(), portfolio("b"))
        self.assertEqual("b", independent["portfolio"])
        with self.assertRaises(ValueError):
            self.d.observe(event(first, "released", receipt={"key": first["key"], "rejected": "no"}))

    def test_guard_and_pause_preserve_existing_work(self):
        first, = self.tick(portfolio())
        self.assertEqual([], self.tick(portfolio("b"), halt=True))
        self.assertEqual([], self.tick(portfolio("b"), host="critical"))
        self.assertEqual([], self.tick(portfolio("b"), external={"author": 9}))

        def denied(state):
            raise ValueError("lost controller lease")

        self.d.guard = denied
        with self.assertRaisesRegex(ValueError, "lost controller"):
            self.tick(portfolio("b"))
        self.assertTrue(self.d.observe(event(first, "admitted", agent_id="agent")))
        self.assertFalse(self.d.observe(event(first, "admitted", agent_id="agent")))
        self.assertEqual(1, len(self.db.read()["requests"]))

    def test_blocked_successor_does_not_stall_an_independent_owner(self):
        first, _ = self.completed()
        competing = portfolio("b")
        competing["checkpoints"][0]["writes"] = ["rules/a-1.py"]
        self.tick(competing, sources={})
        independent, = self.tick(portfolio("c"))
        self.assertEqual("c", independent["portfolio"])
        held = self.db.read()["leases"]["claims"][first["lease_key"]]
        self.assertEqual(0, held["index"])
        self.assertEqual(1, len(held["seals"]))

    def test_bool_guard_vetoes_issuance_before_journaling(self):
        self.d.guard = lambda state: False
        with self.assertRaisesRegex(ValueError, "guard denied"):
            self.tick(portfolio())
        self.assertEqual({}, self.db.read())

    def test_heavy_reservations_and_distinct_support_settings(self):
        jobs = [dict(id=name, role="tester", priority=1, heavy=True) for name in "xy"]
        jobs.append(dict(id="review", role="certifier", priority=2, requested_effort="medium"))
        actions = self.tick(portfolio(), support=jobs, heavy_slots=1, requested_effort="high")
        self.assertEqual(["author", "tester", "certifier"], [a["role"] for a in actions])
        self.assertEqual("medium", self.db.read()["requests"][actions[-1]["key"]]["runtime"]
                         ["requested_effort"])

    def test_duplicate_native_identity_is_rejected_and_rolled_back(self):
        a, b = self.tick(portfolio("a"), portfolio("b"))
        self.d.observe(event(a, "admitted", agent_id="native"))
        with self.assertRaisesRegex(ValueError, "already assigned"):
            self.d.observe(event(b, "admitted", agent_id="native"))
        self.assertEqual("spawn_requested", self.db.read()["requests"][b["key"]]["runtime"]["kind"])


if __name__ == "__main__":
    unittest.main()
