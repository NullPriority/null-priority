"""Synthetic planner tests only."""
import json
import unittest

from flow_verify import plan, route, screen


A, B, C = "test_a.X.test_a", "test_b.Y.test_b", "test_c.Z.test_c"
CONFIG = dict(head="a" * 40, tree="b" * 40, catalogs=["compact"])
HOST = dict(cpu=16, slots=12, physical_free_gib=32, commit_free_gib=32,
            peak_gib=1.6, peak_commit_gib=2)


def card(oid, *tests):
    return dict(oracle_id=oid, worker="writer-" + oid, write_paths=["tests/unit.py"],
                tests=list(tests))


def receipt(p, task):
    return dict(task_id=task["task_id"], head=p["head"], tree=p["tree"],
                catalog=task["catalog"], environment=task["environment"], status="pass",
                cases=[dict(selector=s, status="pass") for s in task["selectors"]])


class Planner(unittest.TestCase):
    def setUp(self):
        self.cards = [card("one", A, B), card("two", "tests." + A), card("three", C)]
        self.p = plan(self.cards, CONFIG, resources=dict(HOST, slots=1))
        self.r = receipt(self.p, self.p["tasks"][0])

    def test_shared_case_and_small_repair(self):
        self.assertEqual(len(self.r["cases"]), 3)
        self.assertEqual(route(self.p, [self.r])["status"], "pass")
        self.r["cases"][0]["status"] = self.r["status"] = "fail"
        out = route(json.loads(json.dumps(self.p)), [self.r])
        self.assertEqual(out["rerun"][0]["selectors"], [A])
        self.assertEqual(out["failures"][0]["workers"], ["writer-one", "writer-two"])
        self.assertEqual(out["cards"]["three"]["status"], "pass")
        self.assertEqual(out["cards"]["two"]["status"], "blocked")
        new = plan(self.cards, dict(CONFIG, head="c" * 40), resources=dict(HOST, slots=1))
        self.assertEqual(route(new, [self.r])["status"], "blocked")
        self.assertNotEqual(self.r["task_id"], new["tasks"][0]["task_id"])

    def test_incomplete_or_stale_never_green(self):
        r = self.r
        for rows in ([], [r, r], [r, {}], [dict(r, cases=r["cases"][:-1])],
                     [dict(r, cases=r["cases"] + [r["cases"][0]])],
                     [dict(r, cases=[{}])], [dict(r, status="setup_error")],
                     [dict(r, status="fail")], [dict(r, tree="c" * 40)],
                     [dict(r, catalog="pinned")], [dict(r, environment="other")]):
            out = route(self.p, rows)
            self.assertEqual(out["status"], "blocked")
            self.assertTrue(all(c["status"] == "blocked" for c in out["cards"].values()))

    def test_inventory_and_invalid_input(self):
        cfg = dict(CONFIG, inventory={"compact": {"default": [A, B]}})
        p = plan([card("one", "test_a", "test_a.X", A)], cfg, resources=HOST)
        self.assertEqual(p["tasks"][0]["selectors"], [A])
        for rows in ([], [card("one", A), card("one", B)], [card("", A)], [card("one")],
                     [card("one", C)], [dict(card("one", A), head="c" * 40)]):
            with self.assertRaises(ValueError):
                plan(rows, cfg, resources=HOST)
        with self.assertRaises(ValueError):
            plan([card("one", "test_a")], CONFIG, resources=HOST)

    def test_lanes_and_exclusive(self):
        gate = "local.astra_gates.Production.test_pinned_snapshot"
        tests = [A, dict(selector=A, environment="native"), dict(selector=gate, catalog="pinned")]
        p = plan([card("one", *tests)], dict(CONFIG, catalogs=["compact", "pinned"]), resources=HOST)
        self.assertEqual(len(p["tasks"]), 5)
        self.assertTrue(p["tasks"][0]["exclusive"])
        self.assertEqual(p["stages"][0], [p["tasks"][0]["task_id"]])
        self.assertEqual(route(p, [receipt(p, t) for t in p["tasks"]])["status"], "pass")
        with self.assertRaises(ValueError):
            plan([card("one", dict(selector=gate, catalog="compact"))], CONFIG, resources=HOST)

    def test_longest_first_with_setup(self):
        history = dict(timings={"compact": {"default": {
            "seconds": {A: 4, B: 8, C: 2}, "setup": {"test_c": 1}}}})
        p = plan(self.cards, CONFIG, resources=dict(HOST, cpu=2), history=history)
        self.assertEqual([t["selectors"] for t in p["tasks"]], [[B], [A, C]])
        self.assertEqual([t["seconds"] for t in p["tasks"]], [8, 7])

    def test_new_attempt_rejects_same_source_receipt(self):
        retry = plan(self.cards, dict(CONFIG, attempt="retry-1"), resources=dict(HOST, slots=1))
        self.assertEqual(route(retry, [self.r])["status"], "blocked")

    def test_class_grouping_and_explicit_isolation(self):
        other = "test_a.Y.test_one"
        cfg = dict(CONFIG, group_by="class")
        p = plan([card("one", A, other)], cfg, resources=HOST)
        self.assertEqual(len(p["tasks"]), 2)
        p = plan([card("one", A, dict(selector=other, exclusive=True), B)], cfg, resources=HOST)
        self.assertEqual(p["tasks"][0]["selectors"], [A, other])
        self.assertTrue(p["tasks"][0]["exclusive"])
        self.assertFalse(p["tasks"][1]["exclusive"])

    def test_capacity_and_observed_rate(self):
        for override, expected in [({}, 8), (dict(commit_free_gib=13), 5),
                                   (dict(physical_free_gib=10), 4), (dict(cpu=3), 3),
                                   (dict(slots=0), 0), (dict(peak_gib=10), 2)]:
            p = plan(self.cards, CONFIG, resources=dict(HOST, **override))
            self.assertEqual(p["processes"], expected)
            if not expected:
                self.assertFalse(p["stages"])
                self.assertEqual(route(p, [receipt(p, t) for t in p["tasks"]])["status"], "blocked")
        history = dict(samples=[dict(processes=n, cases_per_second=r)
                                for n, r in [(4, 8), (8, 7), (10, 15)]])
        self.assertEqual(plan(self.cards, CONFIG, resources=HOST, history=history)["processes"], 4)


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(CONFIG, catalogs=["compact", "pinned"])
        self.cards = [card("one", dict(selector=A, screen=True), B),
                      card("two", A, C)]
        self.p = plan(self.cards, self.cfg, resources=HOST)
        self.first = [t for t in self.p["tasks"] if t["screen"]]

    def test_first_method_has_both_owners_and_preserves_both_data_sets(self):
        self.assertEqual(1, len(self.first))
        self.assertEqual(self.first[0]["owners"], {A: ["one", "two"]})
        self.assertEqual(self.first[0]["catalog"], "compact")
        records = [receipt(self.p, t) for t in self.p["tasks"]]
        remaining = screen(self.p, records[:1])
        self.assertFalse(remaining["acceptance"])
        self.assertEqual("continue", remaining["status"])
        self.assertEqual("blocked", route(self.p, records[:1])["status"])
        self.assertEqual("pass", route(self.p, records)["status"])
        self.assertEqual(self.p["stages"][1:], remaining["stages"])
        self.assertEqual(len(remaining["stages"]), 1)
        by_id = {t["task_id"]: t for t in self.p["tasks"]}
        self.assertEqual(["compact", "pinned"], [by_id[i]["catalog"] for i in remaining["stages"][0][:2]])
        actual = [(t["catalog"], s) for t in by_id.values() for s in t["selectors"]]
        self.assertCountEqual(actual, [(c, s) for c in self.cfg["catalogs"] for s in (A, B, C)])

    def test_red_or_missing_stops_second_stage_without_fictitious_failures(self):
        r = receipt(self.p, self.first[0])
        failed = dict(r, status="fail", cases=[dict(selector=A, status="fail")])
        for receipts in ([], [r, r], [dict(r, head="b"*40)], [failed]):
            result = screen(self.p, receipts)
            self.assertEqual("blocked", result["status"])
            self.assertFalse(result["stages"])
            self.assertEqual([A], [f["selector"] for f in result["failures"]])
            self.assertEqual(["writer-one", "writer-two"], result["failures"][0]["workers"])

    def test_history_cannot_change_current_coverage(self):
        for enabled in (True, False):
            cfg = dict(self.cfg, screen_first=enabled)
            p = plan([card("one", A, B)], cfg, resources=HOST, history={"failed_selectors": [A, C]})
            self.assertEqual(4, sum(len(t["selectors"]) for t in p["tasks"]))
            self.assertEqual([A] if enabled else [], [s for t in p["tasks"] if t["screen"] for s in t["selectors"]])

    def test_screening_rejects_ambiguous_input_and_preserves_exclusivity(self):
        for spec in (dict(selector=A, screen=1), dict(selector="test_a", screen=True)):
            with self.assertRaises(ValueError):
                plan([card("one", spec)], self.cfg, resources=HOST)
        other = "test_a.Y.test_other"
        p = plan([card("one", dict(selector=A, exclusive=True, screen=True), other)], CONFIG, resources=HOST)
        self.assertTrue(p["tasks"][0]["exclusive"])
        self.assertEqual([A, other], p["tasks"][0]["selectors"])
        p = plan(self.cards, self.cfg, resources=dict(HOST, slots=0))
        self.assertEqual("blocked", screen(p, [])["status"])

    def test_runtime_change_invalidates_early_receipts(self):
        a, b = [plan(self.cards, dict(self.cfg, inputs_sha256=v*64), resources=HOST) for v in "ab"]
        self.assertEqual("blocked", screen(b, [receipt(a, a["tasks"][0])])["status"])
        with self.assertRaises(ValueError):
            plan(self.cards, dict(self.cfg, inputs_sha256="unbound"), resources=HOST)


if __name__ == "__main__":
    unittest.main()
