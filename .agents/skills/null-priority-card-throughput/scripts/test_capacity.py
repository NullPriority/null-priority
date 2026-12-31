import json
import unittest
from unittest.mock import patch

import capacity
from policy import resolve


def queue(**changes):
    return {**dict(ready=0, integration=0, successor=0), **changes}


class CapacityTests(unittest.TestCase):
    def setUp(self):
        self.policy = resolve({}, {})
        self.obs = dict(host="green", qualified=10, queues={"default": queue()})

    def assess(self, previous=None, **changes):
        return capacity.assess(self.policy, {**self.obs, **changes}, previous or {})

    def test_portfolios_do_not_consume_ready_budget(self):
        self.assertGreaterEqual(self.assess()["openings"]["default"], 10)
        result = self.assess(queues={"default": queue(active_authors=10)})
        self.assertFalse(result["paused"])
        measurement = result["stages"]["default"]["ready"]
        self.assertEqual(0, measurement["ids"])
        self.assertEqual(25, measurement["peak"])
        self.assertTrue(measurement["estimated"])

    def test_latches_are_independent_per_stage_and_class_even_after_restart(self):
        for stage, marks in self.policy["watermarks"].items():
            with self.subTest(stage=stage):
                row = queue(**{stage: marks["high"]})
                self.obs["queues"] = dict(slow=row, fast=queue())
                blocked = self.assess()
                self.assertEqual({"slow": [stage]}, blocked["blocked"])
                self.assertTrue(blocked["author_allowed"])
                self.assertEqual(0, blocked["openings"]["slow"])
                self.assertGreater(blocked["openings"]["fast"], 0)
                missing = self.assess(json.loads(json.dumps(blocked)), queues={})
                self.assertEqual([], missing["known"])
                row[stage] = marks["low"] + 1
                self.assertEqual(["slow"], self.assess(missing)["paused"])
                row[stage] -= 1
                self.assertEqual([], self.assess(blocked)["paused"])

    def test_backlog_and_near_term_arrivals_charge_service_only_once(self):
        row = queue(ready=50, forecast={"ready": 10})
        self.obs["queues"] = {"route": row}
        self.assertEqual(["route"], self.assess()["paused"])
        row["service_seconds"] = {"ready": 30}
        self.assertEqual(4, self.assess()["openings"]["route"])
        row["service_seconds"] = {"ready": 120}
        self.assertEqual(["route"], self.assess()["paused"])
        row = queue(ready=1, age_seconds={"ready": 3600})
        self.assertEqual(["route"], self.assess(queues={"route": row})["paused"])

    def test_expansion_requires_evidence_supply_and_room(self):
        self.assertEqual(16, self.assess(qualified=15)["children"])
        self.obs.update(checkpoints=2, first_pass=.9, qualified=13)
        result = self.assess()
        self.assertEqual((13, 2, 3, 20), tuple(result[k] for k in
                         ("authors", "scouts", "testers", "children")))
        for change in (dict(first_pass=.5), dict(qualified=9),
                       dict(queues={"default": queue(successor=240)})):
            self.assertEqual(16, self.assess(**change)["children"])
        self.policy = resolve({}, dict(native_limit=16, managed_authors=10))
        self.assertEqual(10, self.assess(idle_testers=2)["authors"])

    def test_rebalancing_never_exceeds_managed_or_native_limits(self):
        for native in range(21):
            for managed in (0, 7, 18):
                self.policy = resolve({}, dict(native_limit=native, managed_authors=managed))
                result = self.assess(qualified=20, checkpoints=1, first_pass=1, replacements=20,
                                     idle_scouts=2, idle_testers=3)
                self.assertLessEqual(result["authors"], managed)
                self.assertLessEqual(result["children"], native)
                occupied = result["authors"] + result["testers"] + result["scouts"]
                self.assertEqual(result["children"] - occupied, min(native, 2))

    def test_role_changes_preserve_review_integration_and_process_owners(self):
        self.obs.update(qualified=12, replacements=6, idle_scouts=1, idle_testers=2)
        lent = self.assess()
        self.assertEqual((12, 1, 1, 16), tuple(lent[k] for k in
                         ("authors", "scouts", "testers", "children")))
        self.assertEqual(11, self.assess(reserved_testers=2)["authors"])
        self.obs.update(idle_scouts=0, idle_testers=0, replacements=3)
        self.obs["queues"]["default"]["ready"] = 45
        retained = self.assess(lent)
        self.assertEqual(12, retained["authors"])
        self.obs["queues"]["default"]["ready"] = 60
        self.obs["queues"]["other"] = queue()
        self.assertEqual(10, self.assess(retained, replacements=1)["authors"])

    def test_scout_buffer_responds_to_latency_and_repeated_starvation(self):
        self.assertEqual(5, self.assess()["replacement_target"])
        measured = self.assess(scouting_seconds=600, completion_seconds=600, starvation_count=2)
        self.assertEqual(11, measured["replacement_target"])

    def test_busy_producers_and_frozen_candidate_leave_successor_capacity(self):
        self.obs.update(frozen=1, publishing=1, native_builders=1,
                        generation_producers=0, heavy_slots=2)
        result = self.assess(max_add=3)
        self.assertFalse(result["allow_freeze"] or result["allow_publish"] or result["allow_native"])
        self.assertTrue(result["allow_generation"])
        self.assertTrue(result["author_allowed"])
        self.assertEqual(3, result["max_add"])
        self.assertEqual(2, result["heavy_slots"])
        self.assertFalse(self.assess(generation_producers=1)["allow_generation"])
        deferred = self.assess(host="heavy")
        self.assertFalse(deferred["heavy_allowed"])
        self.assertTrue(deferred["author_allowed"])
        self.assertFalse(self.assess()["allow_native"])

    def test_unknown_or_critical_load_blocks_threads_even_with_free_slots(self):
        for host in ("critical", None, "unknown"):
            result = self.assess(host=host, heavy_slots=3)
            self.assertFalse(result["author_allowed"] or result["threads_allowed"])
            self.assertEqual(0, result["max_add"])
            self.assertFalse(result["heavy_allowed"])

    def test_bad_inputs_are_not_empty_queues(self):
        for row in ({}, queue(ready=False), queue(successor=-1), queue(age_seconds=[]),
                    queue(service_seconds={"ready": 0}), queue(forecast={"new": 1}),
                    queue(age_seconds={"ready": float("nan")})):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.assess(queues={"default": row})


class HostTests(unittest.TestCase):
    def sample(self, *, cpu=42, ram=20, commit=100, free=100, **changes):
        args = dict(active=4, limit=20, queue=0, reserve_gib=2, heavy_gib=6, model_gib=1)
        with patch("governor.windows_sample", return_value=(cpu, ram, commit)) as sample, \
             patch("capacity.shutil.disk_usage") as disk:
            disk.return_value.free = free * 2**30
            result = capacity.measure_host(".", **{**args, **changes})
            sample.assert_called_once_with()
            return result

    def test_shared_sample_with_per_thread_overhead_and_distinct_heavy_pressure(self):
        result = self.sample(green_streak=1)
        self.assertEqual("heavy", result["host"])
        self.assertEqual(16, result["max_add"])
        self.assertEqual(16, result["governor"]["model_max_add"])
        self.assertEqual(0, result["governor"]["max_add"])
        self.assertEqual("red", result["heavy_governor"]["state"])
        self.assertEqual("green", self.sample(active=17, green_streak=1)["host"])
        self.assertEqual(3, self.sample(active=17, green_streak=1)["max_add"])
        self.assertEqual(0, self.sample(active=20, green_streak=1)["max_add"])

    def test_measured_author_only_after_two_readings(self):
        costs = dict(ram=3.9, reserve_gib=.2, model_gib=.55, heavy_gib=1)
        first = self.sample(**costs)
        self.assertEqual(0, first["max_add"])
        second = self.sample(**costs, green_streak=first["governor"]["green_streak"])
        self.assertEqual(3, second["max_add"])
        self.assertAlmostEqual(2.05, second["governor"]["after_reserve_gib"])
        self.assertTrue(second["governor"]["model_only"])
        self.assertEqual("red", second["heavy_governor"]["state"])
        actual = capacity.assess(resolve({}, {}), dict(
            **second, queues={"default": queue()}, heavy_slots=3, frozen=0, publishing=0,
            native_builders=0, generation_producers=0), {})
        self.assertTrue(actual["author_allowed"])
        for key in ("scouts", "testers", "consolidators", "certifiers", "heavy_slots",
                    "allow_native", "allow_generation", "allow_freeze", "allow_publish"):
            self.assertFalse(actual[key], key)
        self.assertEqual(1, self.sample(ram=2.8, reserve_gib=.2, model_gib=.55, green_streak=1)["max_add"])
        self.assertEqual(0, self.sample(ram=1.99, reserve_gib=0, model_gib=None, green_streak=1)["max_add"])

    def test_projected_threshold_and_pressure_reset(self):
        for state, changes in (
                ("red", dict(ram=2.49)), ("red", dict(commit=2.4999)),
                ("red", dict(cpu=91)), ("amber", dict(cpu=80)),
                ("red", dict(queue=76)), ("amber", dict(queue=41)),
                ("red", dict(free=24)), ("red", dict(quota=True)), ("amber", dict(hold=True))):
            with self.subTest(changes=changes):
                result = self.sample(green_streak=1, reserve_gib=0, model_gib=.5, **changes)
                self.assertEqual(state, result["governor"]["state"])
                self.assertEqual(0, result["governor"]["green_streak"])
                self.assertEqual(0, result["max_add"])
                self.assertEqual("critical", result["host"])
        self.assertEqual(1, self.sample(ram=2.5, reserve_gib=0, model_gib=.5, green_streak=1)["max_add"])

    def test_separate_commit_peaks_and_reserve_override(self):
        import governor

        args = dict(commit=8, model_commit_gib=2, heavy_commit_gib=1, green_streak=1)
        sample = self.sample(**args)
        self.assertEqual(2, sample["max_add"])
        self.assertEqual(2, sample["governor"]["after_reserve_gib"])
        self.assertEqual("heavy", sample["host"])
        self.assertEqual(2, governor._model_slots(sample["governor"]))
        with self.assertRaises(ValueError):
            governor._model_slots(dict(sample["governor"], commit_free_gib=7.99))
        with patch("governor.Path.read_bytes", return_value=b'{"verification":{"reserve_gib":4}}'):
            self.assertEqual(1, self.sample(**args)["max_add"])
            with self.assertRaises(ValueError):
                governor._model_slots(sample["governor"])
        for value in (1.99, True, None, "2", float("inf")):
            raw = json.dumps({"verification": {"reserve_gib": value}}).encode()
            with self.subTest(value=value), patch("governor.Path.read_bytes", return_value=raw), self.assertRaises(ValueError):
                self.sample(**args)
        for key in ("model_commit_gib", "heavy_commit_gib"):
            with self.assertRaises(ValueError):
                self.sample(**{**args, key: 0})

    def test_live_pressure_requires_two_healthy_samples_in_each_lane(self):
        from types import SimpleNamespace
        import factory

        resources = dict(active=1, queue=0, heavy_gib=2, model_gib=1, hold=False, quota=False)
        for first, expected in ((2.99, "critical"), (4.99, "heavy"), (5, "green")):
            with self.subTest(first=first), patch("capacity.shutil.disk_usage") as disk, \
                    patch("governor.windows_sample", side_effect=[(30, 10, first), (30, 10, 10)]):
                disk.return_value.free = 100 * 2**30
                result = factory.pressure(SimpleNamespace(workspace="."), {"max_children": 2},
                                          {"resources": resources})
                self.assertEqual(expected, result["host"])

    def test_regular_capacity_rechecks_live_commit_and_hysteresis(self):
        import governor

        sample = governor.evaluate(30, 12, 100, 0, 1, 6, 1, 1, commit_free_gib=3)
        cap = dict(author_cap=6, active_authors=1)
        self.assertEqual(3, governor.bounded_capacity(cap, sample)["author_cap"])
        for invalid in (dict(commit_free_gib=2.99), dict(green_streak=1), dict(floor_gib=1)):
            with self.assertRaises(ValueError):
                governor.bounded_capacity(cap, {**sample, **invalid})

    def test_missing_model_cost_preserves_legacy_ramp_and_hard_limits(self):
        self.assertEqual(2, self.sample(model_gib=None, green_streak=1)["max_add"])
        self.assertEqual(0, self.sample(model_gib=None)["max_add"])
        for change in (dict(quota=True), dict(hold=True), dict(queue=100), dict(reserve_gib=19)):
            blocked = self.sample(**change)
            self.assertEqual("critical", blocked["host"])
            self.assertEqual(0, blocked["max_add"])
        with self.assertRaises(ValueError):
            self.sample(model_gib=0)
