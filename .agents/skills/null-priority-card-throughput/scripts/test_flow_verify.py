"""Synthetic planner tests only."""
import json
import unittest

from flow_verify import plan, route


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


if __name__ == "__main__":
    unittest.main()
