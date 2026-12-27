"""Synthetic controller scenarios. No native sessions, signed proofs or campaign data."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from tempfile import TemporaryDirectory
from threading import Barrier
import sys
import unittest
from uuid import UUID

from dispatch import Dispatcher
from journal import Journal
from policy import resolve
from portfolios import prepare
from verification import tester_handoff


BASE = "a" * 40
SEALED = "b" * 40


def at(seconds):
    return (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds)).isoformat()


def event(action, kind, seconds, **extra):
    """Simulate the normalized observations downstream of native evidence validation."""
    row = {k: action[k] for k in ("key", "role", "lane")}
    native = "followup_task" if action["kind"] == "continue" else "spawn_agent"
    row.update(kind=kind, at=at(seconds), observation_source=native)
    if kind not in ("rejected", "uncertain", "released"):
        row["agent_id"] = action.get("agent_id") or "synthetic-" + action["lane"]
        if kind != "admitted":
            source = {"working": "signed_progress", "checkpoint": "hub"}.get(kind, "rollout")
            row.update(invocation_id="turn-" + action["key"], observation_source=source)
    if kind == "started":
        row.update(model="gpt-6.3-astra", effort="medium" if action["role"] == "certifier" else "high")
    return {**row, **extra}


def seal(lease, handoff="synthetic-handoff"):
    return dict(key=lease, index=0, source=BASE, commit=SEALED,
                handoff=handoff, ack="synthetic-ack", unresolved=[])


class FactoryScenarios(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        self.journal = Journal(self.root)
        self.policy = resolve({}, {"native_limit": 16})
        self.dispatcher = Dispatcher(self.journal, self.policy)
        self.obs = dict(controller="synthetic", parent_id="synthetic-parent", can_continue=True,
                        native_limit=16, requested_model="gpt-6.3-astra",
                        host="green", qualified=10,
                        queues={"default": dict(ready=0, integration=0, successor=0)})

    def portfolios(self, count, size=1):
        cards = [dict(oracle_id=str(UUID(int=1 + i * size + j, version=4)),
                      owner=f"owner-{i}", priority="P1",
                      route="proven", source=BASE, eligible=True, source_qualified=True,
                      classification="new", write_paths=[f"rules/family_{i}/card_{j}.py"])
                 for i in range(count) for j in range(size)]
        result = prepare(cards, ["proven"], [], self.policy)
        self.assertFalse(result["blockers"])
        self.assertEqual(count, len(result["portfolios"]))
        return result["portfolios"]

    def start(self, actions, seconds=1):
        for kind in ("admitted", "started", "working"):
            for action in actions:
                self.dispatcher.observe(event(action, kind, seconds))
            seconds += 1

    def phases(self):
        return {k: r["runtime"]["kind"] for k, r in self.journal.read()["requests"].items()}

    def test_ten_author_starts_and_three_hundred_distinct_claims(self):
        work = self.portfolios(10, 30)
        actions = self.dispatcher.tick(work, self.obs, at(0))
        self.assertEqual(10, len(actions))
        self.assertEqual({"author"}, {a["role"] for a in actions})
        self.assertEqual(10, len({a["lane"] for a in actions}))
        self.assertEqual({"spawn_requested"}, set(self.phases().values()))
        self.start(actions)
        state = self.journal.read()
        starts = [e for e in state["events"] if e["kind"] == "started"]
        self.assertCountEqual([a["key"] for a in actions], [e["key"] for e in starts])
        self.assertEqual({"working"}, set(self.phases().values()))
        claims = state["leases"]["claims"]
        self.assertEqual({a["lease_key"] for a in actions}, set(claims))
        ids = [oid for claim in claims.values()
               for step in claim["portfolio"]["checkpoints"] for oid in step["ids"]]
        self.assertEqual(300, len(ids))
        self.assertEqual(300, len(set(ids)))
        self.assertEqual([], self.dispatcher.tick(work, self.obs, at(4)))

    def test_refill_during_hour_long_test_uses_bounded_wait(self):
        work = self.portfolios(2, 30)
        author, peer = self.dispatcher.tick(work, self.obs, at(0))
        self.start([author, peer])
        lease = author["lease_key"]
        family = next(p for p in work if p["id"] == author["portfolio"])
        cp = dict(source=SEALED, author=author["lane"], ids=family["checkpoints"][0]["ids"])
        candidate = dict(commit=SEALED, tree="c" * 40, profile="commander_review",
                         inputs_sha256="a" * 64, diff_sha256="b" * 64)
        spec = dict(candidate=candidate, required_selectors=["a.C.test_b"], platform=sys.platform,
                    suite="pinned", backend="focused-unittest")
        job = tester_handoff(cp, spec, "synthetic-tester", 1, [])
        receipt = seal(lease, job["work"])
        self.dispatcher.observe(event(author, "checkpoint", 450, receipt=receipt))
        self.obs["support"] = [dict(id=job["work"], role="tester", priority=1,
                                    source=job["checkpoint"]["source"])]
        tester, = self.dispatcher.tick([], self.obs, at(451))
        self.assertEqual("tester", tester["role"])
        self.assertEqual(job["work"], tester["portfolio"])
        self.start([tester], 452)
        self.dispatcher.observe(event(tester, "waiting", 455))
        self.obs.update(sources={lease: SEALED}, support=[])
        elapsed = 455
        sent = []

        def read(timeout):
            nonlocal elapsed
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, self.policy["refill_seconds"])
            elapsed += timeout
            events = [event(author, "completed", 480)] if elapsed >= 480 else []
            return [], self.obs, events

        def send(action):
            sent.append(action)
            return event(action, "admitted", elapsed)

        for _ in range(25):
            self.dispatcher.poll(read, send, lambda: at(elapsed))
            if elapsed >= 480:
                break
        resumed, = sent
        self.assertLessEqual(elapsed - 480, self.policy["refill_seconds"])
        self.assertEqual(("continue", author["lane"], lease, 1, SEALED),
                         tuple(resumed[k] for k in ("kind", "lane", "lease_key", "index", "source")))
        self.assertNotEqual(author["key"], resumed["key"])
        self.dispatcher.observe(event(resumed, "started", elapsed + 1))
        phases = self.phases()
        self.assertEqual("started", phases[resumed["key"]])
        self.assertEqual("working", phases[peer["key"]])
        self.assertEqual("waiting", phases[tester["key"]])
        self.dispatcher.observe(event(tester, "completed", 4055))

    def test_racing_requests_ambiguous_spawn_and_reopen(self):
        work = self.portfolios(1)
        barrier = Barrier(2)

        def compete(dispatcher):
            barrier.wait(timeout=5)
            return dispatcher.tick(work, self.obs, at(0), events=[])

        other = Dispatcher(Journal(self.root), self.policy)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(compete, [self.dispatcher, other])
        winner, = first + second
        self.dispatcher.observe(event(winner, "uncertain", 1, reason="missing response"))
        restarted = Dispatcher(Journal(self.root), self.policy)
        with self.assertRaisesRegex(ValueError, "reconcile"):
            restarted.tick(work, self.obs, at(2))
        self.assertEqual([], restarted.tick(work, self.obs, at(2), events=[]))
        restarted.reconcile([event(winner, "admitted", 3)], at(3))
        restarted.observe(event(winner, "started", 4))
        self.assertEqual([], restarted.tick(work, self.obs, at(5)))
        self.assertEqual({winner["key"]: "started"}, self.phases())
        self.assertEqual({winner["lease_key"]}, set(self.journal.read()["leases"]["claims"]))

    def test_rejected_request_does_not_record_a_start(self):
        work = self.portfolios(1)
        action, = self.dispatcher.tick(work, self.obs, at(0))
        self.dispatcher.observe(event(action, "rejected", 1, reason="native capacity"))
        state = self.journal.read()
        self.assertFalse(any(e["kind"] == "started" for e in state["events"]))
        self.assertTrue(any(e.get("reason") == "native capacity" for e in state["events"]))
        self.assertEqual([], self.dispatcher.tick(work, self.obs, at(2)))
        receipt = dict(key=action["key"], rejected="synthetic-refusal")
        self.dispatcher.observe(event(action, "released", 3, receipt=receipt))
        retry, = self.dispatcher.tick(work, self.obs, at(4))
        self.assertEqual(("spawn", action["portfolio"]), (retry["kind"], retry["portfolio"]))
        self.assertNotEqual(action["key"], retry["key"])
        self.assertEqual({retry["key"]}, set(self.journal.read()["leases"]["claims"]))

    def test_unknown_native_limit_requires_a_response_before_next_request(self):
        work = self.portfolios(3)
        dispatcher = Dispatcher(self.journal, resolve({}, {}))
        self.obs.pop("native_limit")
        first, = dispatcher.tick(work, self.obs, at(0))
        self.assertEqual([], dispatcher.tick(work, self.obs, at(1)))
        dispatcher.observe(event(first, "admitted", 2))
        second, = dispatcher.tick(work, self.obs, at(3))
        self.assertNotEqual(first["portfolio"], second["portfolio"])
        dispatcher.observe(event(second, "uncertain", 4, reason="missing response"))
        self.assertEqual([], dispatcher.tick(work, self.obs, at(5)))

    def test_rotation_requires_requalified_source_and_preserves_claim(self):
        work = self.portfolios(1, 30)
        author, = self.dispatcher.tick(work, self.obs, at(0))
        self.start([author])
        lease = author["lease_key"]
        receipt = seal(lease)
        self.dispatcher.observe(event(author, "completed", 4, receipt=receipt,
                                      usage={"occupancy": self.policy["context_limit"]}))
        self.obs["sources"] = {lease: BASE}
        self.assertEqual([], self.dispatcher.tick(work, self.obs, at(5)))
        self.obs["sources"] = {lease: SEALED}
        rotated, = self.dispatcher.tick(work, self.obs, at(6))
        self.assertEqual(("spawn", SEALED, lease, author["lane"]),
                         tuple(rotated[k] for k in ("kind", "source", "lease_key", "lane")))
        self.assertNotEqual(author["agent_path"], rotated["agent_path"])
        claims = self.journal.read()["leases"]["claims"]
        self.assertEqual({lease}, set(claims))
        self.assertEqual([receipt], claims[lease]["seals"])

    def test_ready_backpressure_resumes_at_low_watermark(self):
        work = self.portfolios(3)
        work[2]["queue"] = "independent"
        self.obs["queues"]["independent"] = dict(ready=0, integration=0, successor=0)
        queue = self.obs["queues"]["default"]
        queue["ready"] = 60
        launched, = self.dispatcher.tick(work, self.obs, at(0))
        self.assertEqual(work[2]["id"], launched["portfolio"])
        queue["ready"] = 45
        self.assertEqual([], self.dispatcher.tick(work[:2], self.obs, at(1)))
        queue["ready"] = 30
        self.assertEqual(2, len(self.dispatcher.tick(work[:2], self.obs, at(2))))

    def test_idle_support_can_lend_only_unoccupied_slots(self):
        work = self.portfolios(12)
        self.obs.update(qualified=12, idle_scouts=1, idle_testers=1, replacements=6)
        self.obs["support"] = [dict(id=role, role=role, priority=1)
                               for role in ("tester", "scout", "certifier", "consolidator")]
        actions = self.dispatcher.tick(work, self.obs, at(0))
        self.assertCountEqual(["author"] * 12 + ["tester", "scout", "certifier", "consolidator"],
                              [a["role"] for a in actions])
        self.assertEqual(16, len({a["lane"] for a in actions}))
        author = next(a for a in actions if a["role"] == "author")
        reviewer = next(a for a in actions if a["role"] == "certifier")
        tester = next(a for a in actions if a["role"] == "tester")
        self.start([author, reviewer, tester])
        self.dispatcher.observe(event(tester, "waiting", 4))
        self.obs.update(idle_scouts=0, idle_testers=0, replacements=0, reserved_testers=1)
        self.obs["queues"]["default"]["ready"] = 60
        self.obs["support"].append(dict(id="backlog", role="tester", priority=1))
        self.assertEqual([], self.dispatcher.tick(work, self.obs, at(5)))
        receipt = seal(author["lease_key"])
        self.dispatcher.observe(event(author, "completed", 6, receipt=receipt))
        self.dispatcher.observe(event(author, "released", 7, receipt=receipt))
        replacement, = self.dispatcher.tick(work, self.obs, at(8))
        self.assertEqual(("tester", "backlog"), (replacement["role"], replacement["portfolio"]))
        self.assertNotIn(replacement["lane"], {a["lane"] for a in actions})
        phases = self.phases()
        self.assertEqual("waiting", phases[tester["key"]])
        self.assertEqual("working", phases[reviewer["key"]])

    def test_conflicts_protect_all_ids_but_only_current_mutation_paths(self):
        busy, duplicate, shared, future = self.portfolios(4, 30)
        first, = self.dispatcher.tick([busy], self.obs, at(0))
        self.start([first])

        def proposal(family, **changes):
            card = {**family["cards"][0], **changes}
            return prepare([card], ["proven"], [], self.policy)["portfolios"][0]

        duplicate = proposal(duplicate, oracle_id=busy["checkpoints"][-1]["ids"][-1])
        shared = proposal(shared, write_paths=busy["checkpoints"][0]["writes"][:1])
        future = proposal(future, write_paths=busy["checkpoints"][1]["writes"][:1])
        independent, = self.dispatcher.tick([duplicate, shared, future], self.obs, at(4))
        self.assertEqual(future["id"], independent["portfolio"])
        self.assertNotEqual(first["lane"], independent["lane"])
        self.assertEqual("working", self.phases()[first["key"]])
