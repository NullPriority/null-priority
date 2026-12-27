import copy
import json
import unittest
from datetime import UTC, datetime, timedelta

from metrics import report


def at(seconds):
    return (datetime(2026, 1, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds)).isoformat()


def event(seconds, kind, *ids, **fields):
    return dict(kind=kind, at=at(seconds), ids=list(ids), **fields)


def measure(events, end):
    return report(events, at(-1800), at(0), at(end))


class MetricsTests(unittest.TestCase):
    def test_catch_up_uses_original_clocks_and_unique_interval_transitions(self):
        events = [
            event(0, "started", "a"),
            event(300, "screened", "a", "a", "b"),
            event(3600, "passing", "a"),
            event(3700, "passing", "a", "b"),
            event(4500, "migration"),
            event(6000, "published", "a"),
            event(7201, "promoted", "a"),
            event(8000, "locally_approved", "b"),
            event(11000, "accepted", "a", cohort_started_at=at(700)),
            event(12000, "accepted", "a"),
        ][::-1]
        saved = copy.deepcopy(events)
        data = measure(events, 16200)
        self.assertEqual(events, saved)
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertEqual(data["setup_seconds"], 1800)
        self.assertEqual(data["session_net_per_hour"], 1 / 5)
        self.assertEqual(data["migration_at"], at(4500))
        self.assertEqual(data["cumulative"]["net_per_hour"], 1 / 4.5)
        self.assertEqual(data["trailing_three_hours"]["net_per_hour"], 1 / 3)
        self.assertEqual(data["partial"]["elapsed_seconds"], 1800)
        self.assertEqual(data["cumulative"]["cohort_latency_seconds"], [10300])
        hours = data["hourly"]
        self.assertEqual([h["history_incomplete"] for h in hours], [True, True, False, False])
        self.assertEqual([h["net_accepted"] for h in hours], [0, 0, 0, 1])
        self.assertEqual([h["stages"]["passing"] for h in hours], [1, 1, 0, 0])
        self.assertEqual(hours[0]["stages"]["started"], 1)
        self.assertEqual(hours[0]["screened_per_hour"], 2)
        self.assertEqual(hours[1]["stages"]["published"], 1)
        self.assertEqual(hours[2]["stages"]["promoted"], 1)
        self.assertEqual(hours[2]["stages"]["locally_approved"], 1)

    def test_net_deltas_exclude_repairs_and_retries_and_count_losses_once(self):
        data = measure([
            event(-1, "carry_in", "inherited"),
            event(10, "repair", "old"),
            event(50, "accepted", "new", "old", "inherited"),
            event(100, "hold", "new", "incomplete"),
            event(3610, "regression", "new", "prior"),
            event(3620, "withdrawal", "new"),
            event(7300, "resolved", "new"),
            event(7310, "accepted", "new"),
        ], 10800)
        self.assertIsNone(data["partial"])
        self.assertEqual([h["net_accepted"] for h in data["hourly"]], [1, -2, 1])
        total = data["cumulative"]
        self.assertEqual(total["stages"]["accepted"], 3)
        self.assertEqual(total["carry_in_accepted"], 1)
        self.assertEqual(total["repair_accepted"], 1)
        self.assertEqual(total["newly_accepted"], 1)
        self.assertEqual(total["restored"], 1)
        self.assertEqual(total["lost"], 2)
        self.assertEqual(total["unresolved_holds"], 1)
        self.assertEqual(total["net_accepted"], 0)

    def test_same_receipt_classification_and_role_specific_start(self):
        total = measure([
            event(0, "started", "a", lane="test", role="tester"),
            event(10, "accepted", "a", "A", "b", "c", role="hub"),
            event(10, "carry_in", "a", "b"),
            event(10, "repair", "a"),
        ], 60)["cumulative"]
        self.assertEqual(total["stages"]["started"], 0)
        self.assertEqual(total["stages"]["accepted"], 3)
        self.assertEqual(total["carry_in_accepted"], 1)
        self.assertEqual(total["repair_accepted"], 1)
        self.assertEqual(total["newly_accepted"], 1)

    def test_dispatch_durations_and_roles_span_boundaries(self):
        def turn(time, kind, lane="one", role="author"):
            return event(time, kind, "a" if lane == "one" else "b", lane=lane, role=role)

        events = [
            turn(0, "started"), turn(0, "started", "tests", "tester"),
            turn(10, "working"), turn(100, "admitted", "two"),
            turn(1800, "started", "two"), turn(2700, "waiting", "two"),
            turn(3400, "completed"), turn(3401, "released"),
            event(3500, "dispatch", unfilled_reason="scheduler_delay", queue_age_seconds=90),
            turn(3600, "spawn_requested"), turn(3610, "admitted"), turn(3650, "started"),
            event(3800, "dispatch", unfilled_reason="supply", eligible_ids=0,
                  queue_age_seconds={}, service_seconds={"default": 5}),
            event(3810, "cache_hit"), event(3811, "invalidation"),
            event(3900, "completed", lane="one", role="author", usage={"occupancy": None}),
        ]
        data = measure(events, 4000)
        hour = data["hourly"][0]
        total = data["cumulative"]
        self.assertEqual(hour["support_lane_seconds"]["tester"]["tests"]["started"], 3600)
        self.assertEqual(hour["observed_author_concurrency"], 4300 / 3600)
        self.assertEqual(hour["author_lane_seconds"]["two"]["waiting"], 900)
        self.assertEqual(hour["starvation_seconds"], 1800)
        self.assertEqual(hour["queue_age_seconds"], 90)
        self.assertEqual(data["partial"]["starvation_seconds"], 50)
        self.assertEqual(total["refill_seconds"], [250])
        self.assertEqual(total["eligible_ids"], 0)
        self.assertIsNone(total["queue_age_seconds"])
        self.assertEqual(total["service_seconds"], {"default": 5})
        self.assertEqual(total["capacity_seconds"]["supply"], 100)
        self.assertEqual(total["cache"], {"cache_hit": 1, "invalidation": 1})
        self.assertIsNone(total["usage_by_lane"]["one"]["usage"]["occupancy"])

    def test_author_requests_measure_wall_time_until_real_starts(self):
        events = [
            event(0, "spawn_requested", role="author", lane="a"),
            event(0, "continued", role="author", lane="b"),
            event(0, "dispatch", unfilled_reason=None),
            event(10, "admitted", role="author", lane="a"),
            event(20, "started", role="author", lane="a"),
            event(30, "uncertain", role="author", lane="b"),
        ]
        total = measure(events, 50)["cumulative"]
        self.assertEqual(total["starvation_seconds"], 30)
        self.assertEqual(total["capacity_seconds"]["unknown"], 20)
        self.assertEqual(total["observed_author_concurrency"], 30 / 50)

    def test_unknowns_and_zero_elapsed_are_preserved(self):
        data = measure([], 0)
        self.assertEqual(data["hourly"], [])
        for key in ("net_per_hour", "starvation_seconds", "observed_author_concurrency",
                    "tokens", "usage_by_lane", "queue_age_seconds", "cache", "allowance"):
            self.assertIsNone(data["cumulative"][key])
        self.assertEqual(measure([], 3600)["cumulative"]["capacity_seconds"], {"unknown": 3600})

    def test_trailing_window_excludes_older_gains_and_boundary(self):
        data = measure([event(3600, "accepted", "a"), event(3601, "accepted", "b")], 14400)
        self.assertEqual(data["trailing_three_hours"]["net_accepted"], 1)
        self.assertEqual(data["cumulative"]["net_accepted"], 2)

    def test_invalid_observations_do_not_become_gains(self):
        for row in (event(3601, "accepted", "a"), event(-1801, "accepted", "a"),
                    {"kind": "accepted", "ids": "abc", "at": at(1)},
                    {"kind": "accepted", "ids": ["a"], "at": "2026-01-01T01:00:00"},
                    event(50, "accepted", "a", cohort_started_at=at(60))):
            with self.subTest(event=row), self.assertRaises(ValueError):
                measure([row], 3600)
