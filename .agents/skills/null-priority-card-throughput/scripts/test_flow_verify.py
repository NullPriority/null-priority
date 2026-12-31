"""Synthetic planner tests only."""
import json
import unittest

from flow_verify import plan, review_ready, route, screen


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


class RollingReviewTests(unittest.TestCase):
    def setUp(self):
        cfg = dict(CONFIG, catalogs=["compact", "pinned"], inputs_sha256="d" * 64)
        self.cards = [card("One", A), card("two", A, B), card("three", C)]
        self.p = plan(self.cards, cfg, resources=HOST)
        self.results = [receipt(self.p, task) for task in self.p["tasks"]]

    def test_ready_with_unrelated_tasks_missing_and_a_shared_waiter(self):
        shared = [r for r in self.results if r["cases"][0]["selector"] == A]
        half = review_ready(self.p, shared[:1])
        self.assertEqual(half["ready"], [])
        self.assertEqual(half["cards"]["one"]["status"], "waiting")
        self.assertEqual(half["failures"], [])
        partial = review_ready(self.p, shared)
        self.assertEqual(partial["ready"], ["one"])
        self.assertEqual(len(partial["cards"]["two"]["waiting"]), 2)
        self.assertEqual(partial["cards"]["three"]["status"], "waiting")
        self.assertFalse(partial["acceptance"])
        self.assertEqual(route(self.p, shared)["status"], "blocked")

    def test_shared_failure_blocks_both_owners_but_not_the_healthy_case_in_same_task(self):
        p = plan(self.cards, CONFIG, resources=dict(HOST, slots=1))
        r = receipt(p, p["tasks"][0])
        r["cases"][0]["status"] = r["status"] = "fail"
        view = review_ready(p, [r])
        self.assertEqual(view["ready"], ["three"])
        self.assertEqual(view["failures"][0]["oracle_ids"], ["one", "two"])
        for oid in ("one", "two"):
            self.assertEqual(view["cards"][oid]["status"], "blocked")
            self.assertEqual(view["cards"][oid]["failures"], [0])
        self.assertFalse(view["acceptance"])

    def test_handoff_is_idempotent_and_source_bound(self):
        p, receipts = self.p, self.results
        before = json.dumps([p, receipts], sort_keys=True)
        view = review_ready(p, receipts)
        key = view["cards"]["one"]["handoff_id"]
        again = review_ready(p, receipts[::-1], handed_off=[key])
        self.assertEqual(again["ready"], ["three", "two"])
        self.assertEqual(again["cards"]["one"]["status"], "handed_off")
        self.assertEqual(before, json.dumps([p, receipts], sort_keys=True))
        for field, value in (("attempt", "retry"), ("tree", "e" * 40),
                             ("head", "f" * 40), ("inputs_sha256", "c" * 64)):
            args = dict(CONFIG, catalogs=["compact", "pinned"], inputs_sha256="d" * 64)
            args[field] = value
            fresh = plan(self.cards, args, resources=HOST)
            new = review_ready(fresh, [receipt(fresh, t) for t in fresh["tasks"]], handed_off=[key])
            self.assertIn("one", new["ready"])
            self.assertNotEqual(key, new["cards"]["one"]["handoff_id"])

    def test_stale_duplicate_and_unknown_receipts_never_become_handoffs(self):
        rows = self.results
        prior = review_ready(self.p, rows)["cards"]["one"]["handoff_id"]
        a = next(r for r in rows if r["cases"][0]["selector"] == A)
        for bad in (dict(a, tree="c" * 40), dict(a, cases=[]), dict(a, environment="other"),
                    dict(a, status="setup_error")):
            out = review_ready(self.p, [bad if r is a else r for r in rows], handed_off=[prior])
            self.assertEqual(out["cards"]["one"]["status"], "blocked")
            self.assertEqual(out["ready"], ["three"])
        self.assertEqual(review_ready(self.p, [*rows, a])["ready"], ["three"])
        self.assertEqual(review_ready(self.p, [*rows, dict(task_id="alien")])["ready"], [])
        self.assertFalse(review_ready(self.p, rows)["acceptance"])

    def test_do_not_trim_or_relabel_a_frozen_plan(self):
        for mutation in ("task", "owner", "stage", "inputs"):
            p = json.loads(json.dumps(self.p))
            if mutation == "task":
                p["tasks"].pop()
            elif mutation == "owner":
                p["tasks"][0]["owners"][A] = ["three"]
            elif mutation == "stage":
                p["stages"].pop()
            else:
                p["inputs_sha256"] = "f" * 64
            with self.assertRaises(ValueError):
                review_ready(p, self.results)
        with self.assertRaises(ValueError):
            review_ready(self.p, self.results, handed_off=["one"])

    def test_screen_or_empty_capacity_does_not_release_later_work(self):
        p = plan([card("one", dict(selector=A, screen=True), B)], CONFIG, resources=HOST)
        first = [receipt(p, t) for t in p["tasks"] if t["screen"]]
        self.assertEqual(review_ready(p, first)["ready"], [])
        self.assertEqual(review_ready(p, first)["cards"]["one"]["status"], "waiting")
        blocked = plan(self.cards, CONFIG, resources=dict(HOST, physical_free_gib=0))
        self.assertEqual(review_ready(blocked, [])["ready"], [])


    def test_receipt_view_rejects_joint_task_and_stage_truncation(self):
        p = json.loads(json.dumps(self.p))
        removed = p["tasks"].pop()["task_id"]
        for group in p["stages"]:
            if removed in group:
                group.remove(removed)
        with self.assertRaisesRegex(ValueError, "complete frozen plan"):
            review_ready(p, [r for r in self.results if r["task_id"] != removed])
        legacy = {k: v for k, v in self.p.items() if k != "review_sha256"}
        self.assertEqual(route(legacy, self.results)["status"], "pass")
        with self.assertRaisesRegex(ValueError, "complete frozen plan"):
            review_ready(legacy, self.results)

    def test_one_slot_can_finish_a_card_before_the_slow_fixture(self):
        cfg = dict(CONFIG, catalogs=["compact", "pinned"])
        history = {"timings": {
            "compact": {"default": {"seconds": {A: 1, B: 12}}},
            "pinned": {"default": {"seconds": {A: 3, B: 1}}},
        }}
        cards = [card("one", A), card("two", B)]
        default = plan(cards, cfg, resources=dict(HOST, slots=1), history=history)
        paired = plan(cards, cfg, resources=dict(HOST, slots=1), history=history, pair_fixtures=True)
        self.assertEqual((len(default["tasks"]), len(paired["tasks"])), (2, 4))
        self.assertEqual(paired["processes"], 1)
        by_id = {t["task_id"]: t for t in paired["tasks"]}
        first = [by_id[k] for k in paired["stages"][0][:2]]
        self.assertEqual([t["selectors"] for t in first], [[A], [A]])
        self.assertEqual({t["catalog"] for t in first}, {"compact", "pinned"})
        self.assertEqual(review_ready(paired, [receipt(paired, t) for t in first])["ready"], ["one"])
        def coverage(p):
            return sorted((t["catalog"], t["environment"], s, ids) for t in p["tasks"]
                          for s, ids in t["owners"].items())
        self.assertEqual(coverage(default), coverage(paired))

    def test_paired_mode_preserves_screens_exclusivity_and_shared_fixtures(self):
        cards = [card("one", dict(selector=A, screen=True), B),
                 card("two", B, "test_b.Y.test_other", dict(selector=C, exclusive=True))]
        p = plan(cards, dict(CONFIG, catalogs=["compact", "pinned"]), resources=HOST,
                 pair_fixtures=True)
        b_tasks = [t for t in p["tasks"] if B in t["selectors"]]
        self.assertEqual(len(b_tasks), 2)
        self.assertTrue(all(t["owners"][B] == ["one", "two"] and len(t["selectors"]) == 2
                            for t in b_tasks))
        by_id = {t["task_id"]: t for t in p["tasks"]}
        self.assertTrue(all(by_id[k]["screen"] for k in p["stages"][0]))
        for group in p["stages"]:
            if any(by_id[k]["exclusive"] for k in group):
                self.assertEqual(len(group), 1)
        self.assertEqual(route(p, [receipt(p, t) for t in p["tasks"]])["status"], "pass")


if __name__ == "__main__":
    unittest.main()
