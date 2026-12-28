import unittest
from flow import observe, settings


class CampaignFlowTests(unittest.TestCase):
    def setUp(self):
        self.cfg = settings()
        self.snap = dict(head="a"*40, tree="b"*40, mode="run", remaining_percent=[51, 98],
                         candidates=[], accepted=[], held=[], submitted=[], team_limit=16, busy=[],
                         checkpoint={"accepted": [], "elapsed_hours": 0}, available_author_starts=12)

    def test_saturate_and_refill(self):
        self.snap["candidates"] = [
            dict(oracle_id=str(i), source=self.snap["head"], owner="o%d" % (i//5),
                 route="optional", priority="P3", eligible=True, source_qualified=True,
                 write_paths=[f"src/p{i}.py"]) for i in range(150)]
        out = observe(self.snap, self.cfg)
        self.assertEqual(out["author_limit"], 12)
        self.assertEqual(len(out["pulls"]), 12)
        self.assertFalse(out["refill"])
        self.assertEqual(out["queue"]["stock"]["ready_cards"], 120)
        self.assertTrue(all(p["author_writes_tests"] and not p["author_runs_tests"]
                            for p in out["queue"]["packets"]))
        self.snap["busy"] = out["queue"]["packets"][:12]
        out = observe(self.snap, self.cfg)
        self.assertTrue(out["refill"])
        self.assertFalse(out["pulls"])

    def test_independent_triggers(self):
        self.snap["submitted"] = [str(i) for i in range(29)] + ["1"]
        result = lambda: observe(self.snap, self.cfg)["verification"]["action"]
        self.assertEqual(result(), "accumulate")
        self.snap["submitted"].append("29")
        self.assertEqual(result(), "freeze")
        self.snap["testing"] = True
        self.assertEqual(result(), "attach")
        self.snap.update(submitted=["a"], testing=False, mode="drain")
        self.assertEqual(result(), "freeze")
        self.assertFalse(observe(self.snap, self.cfg)["pulls"])

    def test_any_window_and_pause(self):
        self.assertEqual(self.cfg["limits"]["stop_remaining_percent"], 0)
        self.cfg = settings({"limits": {"stop_remaining_percent": 20}})
        for windows in ([22, 20], [0], [], [18, 95]):
            self.snap["remaining_percent"] = windows
            r = observe(self.snap, self.cfg)
            self.assertEqual(r["mode"], "pause")
            self.assertFalse(r["pulls"] or r["refill"] or r["scout_enabled"])

    def test_checkpoint_counts_unique_and_losses(self):
        self.snap["checkpoint"]["accepted"] = ["removed", "old"]
        self.snap["accepted"] = ["old"] + [str(i) for i in range(500)] + ["12"]
        check = lambda: observe(self.snap, self.cfg)["checkpoint"]
        self.assertEqual(check()["net"], 499)
        self.assertFalse(check()["review_due"])
        self.snap["accepted"].append("another")
        self.assertTrue(check()["review_due"])
        self.snap["accepted"] = ["old"]
        self.snap["checkpoint"]["elapsed_hours"] = 3
        self.assertTrue(check()["review_due"])

    def test_small_team_and_unknown_setting(self):
        self.snap["team_limit"] = 0
        r = observe(self.snap, self.cfg)
        self.assertEqual(r["author_limit"], 0)
        self.assertEqual(r["support"], [])
        with self.assertRaises(ValueError):
            settings({"team": {"author": 13}})
        with self.assertRaises(ValueError):
            settings({"verification": {"reserve_gib": 1.99}})

    def test_review_ready_cli_handoff_does_not_close_candidate(self):
        import json
        from pathlib import Path
        import tempfile
        from flow import main
        from flow_verify import plan

        cases = ["test_ready.A.test_ok", "test_pending.B.test_ok"]
        cards = [dict(oracle_id=k, worker=k, write_paths=[k], tests=[s])
                 for k, s in zip(("a", "b"), cases)]
        schedule = plan(cards, dict(head="a"*40, tree="b"*40),
                        resources=dict(cpu=8, slots=4, physical_free_gib=16, commit_free_gib=16,
                                       peak_gib=1.5, peak_commit_gib=2))
        results = [dict(task_id=t["task_id"], catalog=t["catalog"], environment=t["environment"],
                        head=schedule["head"], tree=schedule["tree"], status="pass",
                        cases=[dict(selector=cases[0], status="pass")])
                   for t in schedule["tasks"] if cases[0] in t["selectors"]]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            verify_input = dict(cards=cards, identity=dict(head="a"*40, tree="b"*40, attempt="pair"),
                                resources=dict(cpu=8, slots=1, physical_free_gib=16, commit_free_gib=16,
                                               peak_gib=1.5, peak_commit_gib=2))
            path.write_text(json.dumps(verify_input), encoding="utf-8")
            paired = main(["verify", str(path), "--pair-fixtures"])
            self.assertEqual(len(paired["tasks"]), 4)
            self.assertEqual(paired["processes"], 1)
            data = dict(plan=schedule, receipts=results)
            path.write_text(json.dumps(data), encoding="utf-8")
            view = main(["review-ready", str(path)])
            self.assertEqual(view["ready"], ["a"])
            self.assertFalse(view["acceptance"])
            self.assertEqual(main(["route", str(path)])["status"], "blocked")
            data["handed_off"] = [view["cards"]["a"]["handoff_id"]]
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(main(["review-ready", str(path)])["ready"], [])
