"""Queue timing measures elapsed waiting as well as the cost of making a move."""
from copy import deepcopy
import json
from threading import Barrier
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.local_ai_next import NextPilot
from quorune.pilot import PilotMemory
from scripts.local_ai_parallel import aggregate, peak_overlap, split
from scripts.local_ai_table_worker import Examples, StartClock, _batch, publish_report, read_report
from test_local_ai import decision, position
from test_local_ai_policy import issue, spell


def receipt(worker, first, start):
    tables = [dict(seed=first + i, status="win", pilots=4, seats_used=4, matched_s=4, planning_seats=3,
                   accepted={"sensitive": 4}, combat_integrity={"violations": 0}, pending="private",
                   continuations=2, fallback=0) for i in (0, 1)]
    return dict(worker=worker, phase="finished", tables=tables, pilots=8, accepted=8, game_cpu_s=4,
                started=start, sampled=start + 4, durations={"gap": [30, 42], "policy": [3, 10]})


class CoverageTests(TestCase):
    def test_atomic_worker_receipts_survive_sharing_conflicts_without_hiding_bad_data(self):
        row = receipt(1, 30, 1)
        with (patch("scripts.local_ai_table_worker.sleep") as delay,
              patch("scripts.local_ai_table_worker.read_json", side_effect=[PermissionError(), row]) as read,
              patch("scripts.local_ai_table_worker.write_json", side_effect=[PermissionError(), None]) as write):
            publish_report("metrics.json", row)
            write.assert_called_with("metrics.json", row, atomic=True)
            self.assertEqual(row, read_report("metrics.json"))
            self.assertEqual(2, delay.call_count)
            read.side_effect = ValueError("malformed")
            with self.assertRaisesRegex(ValueError, "malformed"):
                read_report("metrics.json")
            self.assertEqual(2, delay.call_count)
            write.side_effect = PermissionError("permanent")
            with self.assertRaisesRegex(PermissionError, "permanent"):
                publish_report("metrics.json", row)
            self.assertLessEqual(sum(c.args[0] for c in delay.call_args_list), .2)

    def test_split_and_overlap_dont_double_count_adjacent_or_zero_duration_intervals(self):
        self.assertEqual([3, 3, 2, 2], split(10, 4))
        self.assertEqual([1] * 10, split(10, 10))
        for args in ((0, 0), (11, 3), (3, 4), (2, 0)):
            with self.assertRaises(ValueError):
                split(*args)
        self.assertEqual(2, peak_overlap([(0, 3), (2, 3), (2, 2), (3, 4)]))

    def test_real_game_and_replay_results_are_separate(self):
        rows = [receipt(0, 80, 1), receipt(1, 82, 2)]
        metrics = aggregate(rows, 4, 2, 80, 0)
        self.assertTrue(metrics["clean"])
        self.assertEqual(4, metrics["peak_active_games"])
        self.assertEqual(16, metrics["pilots"])
        self.assertEqual(12, metrics["planning_seats"])
        self.assertEqual(1.6, metrics["cpu_cores"])
        self.assertEqual(3.2, metrics["accepted_per_s"])
        self.assertNotIn("private", json.dumps(metrics))
        self.assertNotIn("sensitive", json.dumps(metrics))
        metrics = aggregate(rows, 4, 2, 80, 1)
        self.assertTrue(metrics["games_clean"])
        self.assertFalse(metrics["clean"])
        self.assertEqual(0, metrics["replay"]["completed"])
        rows[1]["tables"][0]["status"] = "limit"
        self.assertFalse(aggregate(rows, 4, 2, 80, 0)["clean"])

    def test_ambiguous_or_incomplete_evidence_is_not_a_pass(self):
        first = receipt(0, 80, 1)
        self.assertFalse(aggregate([first], 4, 2, 80, 0)["clean"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            aggregate([first, receipt(1, 81, 1)], 4, 2, 80, 0)
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            aggregate([first], 2, 1, 1, 0)
        for key in ("blocked", "rejected"):
            self.assertFalse(aggregate([{**first, key: 1}], 2, 1, 80, 0)["clean"])
        for key in ("over_budget", "fallback"):
            row = deepcopy(first)
            row["tables"][0][key] = 1
            self.assertFalse(aggregate([row], 2, 1, 80, 0)["clean"])

    def test_batch_replay_is_detached_per_seat_reports_queue_wait_and_never_submits(self):
        request = decision("priority", ["pass", issue("draw", price={"U": 1})])
        obs = position()
        obs["state"]["turn"].update(phase="precombat_main", step="main")
        obs["state"]["players"]["A"]["hand"] = [spell("draw", "{U}", 1, {"draw": 2})]
        obs["state"]["players"]["A"]["mana"] = {"U": 1}
        examples, pilot, memory = Examples(), NextPilot(), PilotMemory()
        for packet, grant in (({**obs, "principal": "pilot:C"}, request), (obs, {**request, "cap": "invalid"}),
                              ({**obs, "decision": {}}, request), ({**obs, "retry": {"attempt": 2}}, request)):
            self.assertIsNone(examples.before(pilot, packet, grant, memory))
        sample = examples.before(pilot, obs, request, memory)
        result = pilot.decide(obs, request, memory)
        examples.after(sample, result, pilot.last_metrics)
        obs.clear()
        self.assertEqual("pilot:A", sample.observation["principal"])
        timer = SimpleNamespace(value=0)
        group = [sample, deepcopy(sample), None]
        burst = _batch(group, 3, Barrier(1, action=StartClock(timer)), timer, 10)
        self.assertTrue(burst[2]["missing"])
        self.assertFalse(any(s["mismatches"] for s in burst[:2]))
        for first, second in zip(burst[0]["queued"], burst[1]["queued"], strict=True):
            self.assertEqual(first[0], second[0])
            self.assertGreater(first[1], first[0])
        self.assertLess(burst[0]["queued"][0][1], burst[1]["queued"][0][1])
        self.assertGreater(burst[0]["queued"][1][1], burst[1]["queued"][1][1])
        report = aggregate([{**receipt(0, 1, 1), "burst": burst}], 2, 1, 1, 3)
        self.assertEqual(2, report["replay"]["peak_outstanding"])
        self.assertEqual(1, report["replay"]["peak_decisions"])
        self.assertFalse(report["clean"])
