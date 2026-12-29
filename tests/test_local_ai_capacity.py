"""Keep measurements, transport metadata and live controller state separate."""
import json
from time import perf_counter, process_time
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from quorune.pilot import PilotResponse
from scripts.local_ai_capacity import Meter, Workload, summary


class TableAccountingTests(TestCase):
    def test_server_phase_report_keeps_only_allowlisted_aggregate_timings(self):
        meter = Workload()
        self.assertEqual({"loop_lag_ms": None, "phases": {}}, meter.report())
        for cost in (1, 2, 5):
            meter.observe({"phases": [{"name": "Rules execution", "cpu_ms": cost, "wall_ms": cost * 4,
                                      "stacks": ["omitted"], "extras": ["secret"]},
                                     {"name": "unreviewed", "private": 3}]})
        meter.loop_lag.extend([40, 5])
        report = meter.report()
        durations = report["phases"]["Rules execution"]
        self.assertEqual(.008, durations["cpu_total_s"])
        self.assertEqual(3, durations["samples"])
        self.assertEqual(20, durations["wall_ms"]["p95"])
        self.assertEqual(40, report["loop_lag_ms"]["max"])
        for private in ("unreviewed", "secret", "stacks", "omitted"):
            self.assertNotIn(private, str(report))

    def test_timing_wraps_independent_instances_without_keeping_their_input(self):
        def new_pilot():
            return SimpleNamespace(milliseconds=500, decide=lambda *_: PilotResponse(
                action_id="pass", automatic_fallback=True,
            ))

        tables = [Meter(i) for i in range(10)]
        pilots = [t.wrap(new_pilot)() for t in tables for _ in range(4)]
        self.assertEqual(40, len({id(p) for p in pilots}))
        for pilot in pilots:
            answer = pilot.decide({"private": "secret"}, {"id": "private"}, None)
            self.assertEqual("pass", answer.action_id)
        report = summary(tables, perf_counter(), process_time(), [])
        self.assertEqual(40, report["pilots"])
        self.assertEqual({"waiting": 10}, report["statuses"])
        self.assertNotIn("secret", json.dumps(report))
        self.assertTrue(all(t["decisions"] == t["fallback"] == 4 for t in report["tables"]))

    def test_no_average_from_empty_table(self):
        t = Meter(4)
        stats = summary([t], perf_counter(), process_time(), ["blocked"])
        self.assertIsNone(stats["policy_ms"])
        self.assertIsNone(stats["same_table_gap_ms"])
        self.assertEqual(1, stats["blocked"])


class ReceiptTimingTests(IsolatedAsyncioTestCase):
    async def test_only_newly_accepted_commands_are_timed(self):
        responses = iter([(True, False), (True, True), (False, False)])

        async def send(*args, **kwargs):
            ok, replay = next(responses)
            return SimpleNamespace(ok=ok, state_changed=ok, replayed=replay)

        actor = SimpleNamespace(command=send, _last_command_by_principal={"pilot:A": {
            "interaction_id": "move", "queue_ms": 3, "execution_ms": 20, "persistence_ms": 25,
        }})
        table = Meter(17, previous=1.)
        submit = table.measure_command(actor)
        with patch("scripts.local_ai_capacity.perf_counter", side_effect=[1.1, 1.2, 1.4, 1.5, 1.6, 1.7]):
            for _ in range(3):
                await submit("pilot:A", SimpleNamespace(command_id="move", capability="private"))
        self.assertEqual({"pilot:A": 1}, table.accepted)
        self.assertEqual(1, table.rejected)
        self.assertEqual([20], table.execute)
        self.assertEqual([25], table.persist)
        self.assertAlmostEqual(200, table.gap[0])
        self.assertAlmostEqual(100, table.receipts[0])
        self.assertNotIn("private", json.dumps(table.report(1)))
