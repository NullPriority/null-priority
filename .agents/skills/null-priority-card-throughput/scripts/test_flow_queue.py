"""Offline queue checks. Opt into the immutable local catalog via FLOW_QUEUE_DB."""
from copy import deepcopy
import os
import unittest

from flow_queue import original_releases, plan


def card(key, **changes):
    return dict(oracle_id=key, source="a"*40, owner="owner", route="route", priority="P3",
                eligible=True, source_qualified=True, write_paths=[f"src/{key}.py"]) | changes


def packets(result):
    return result["packets"] + result["backlog"]


class FlowTests(unittest.TestCase):
    def test_two_rounds_independent_supply_and_replenishment(self):
        rows = [card(f"{i:03}", owner=f"o{i//5:02}") for i in range(155)]
        original = deepcopy(rows)
        result = plan(rows, {})
        self.assertEqual(rows, original)
        self.assertEqual(result, plan(list(reversed(rows)), {}))
        self.assertEqual(result["stock"]["ready_cards"], 120)
        self.assertEqual(len(result["packets"]), 24)
        self.assertEqual(len(result["backlog"]), 7)
        self.assertEqual({p["reason"] for p in result["backlog"]}, {"stock_full"})
        self.assertFalse(result["stock"]["replenish"])
        self.assertTrue(plan(rows[:90], {})["stock"]["replenish"])
        self.assertEqual({p["test_canary_id"] for p in result["packets"]}, {"000"})
        self.assertTrue(all(p["author_writes_tests"] and not p["author_runs_tests"]
                            for p in packets(result)))
        self.assertCountEqual([i for p in packets(result) for i in p["oracle_ids"]],
                              [r["oracle_id"] for r in rows])

    def test_p2_dedup_newest_product_and_owner_split(self):
        new = dict(precon_id="second", release_date="2025-02-01")
        old = dict(precon_id="first", release_date="2023-01-01")
        rows = [card(str(i), precons=[new], priority="P2") for i in range(11)]
        rows += [card("0", precons=[old], priority="P2"),
                 card("earlier", precons=[old], priority="P2", owner="x"),
                 card("saved", priority="P1", owner="z"), card("other", owner="y")]
        result = plan(rows, {})
        self.assertEqual(result, plan(rows[::-1], {}))
        self.assertEqual(result["unique_count"], 14)
        self.assertEqual(result["input_count"], 15)
        self.assertEqual([p["owner"] for p in result["packets"]], ["z", "owner", "x", "y"])
        self.assertEqual(result["packets"][1]["precons"], ["first", "second"])
        self.assertEqual([len(p["oracle_ids"]) for p in result["backlog"]], [5, 1])
        self.assertEqual(sum(p["oracle_ids"].count("0") for p in packets(result)), 1)

    def test_mechanics_and_shared_writes_take_precedence_over_name_order(self):
        rows = [card(str(i), mechanic="a" if i % 2 else "b") for i in range(10)]
        first = plan(rows, {})["packets"][0]
        self.assertEqual(len(first["mechanics"]), 1)
        for row in rows[:5]:
            row["write_paths"].append("tests/shared.py")
        result = plan(rows, {})
        self.assertEqual(set(result["packets"][0]["oracle_ids"]), set("01234"))

    def test_original_not_reprint_unknowns_and_age(self):
        early = dict(set="lea", released_at="1993-08-05")
        later = dict(set="tsp", released_at="2006-10-06")
        rows = [card("a", owner="a", original_release=later),
                card("b", owner="b", released_at="2026-01-01", set="abc"),
                card("c", owner="c", original_release=early | {"reprint": True}),
                card("d", owner="d", urgent=True), card("e", owner="e", age_minutes=101)]
        cfg = dict(original_releases={"b": early}, as_of="2026-12-27", release_as_of="2026-11-27")
        result = plan(rows, cfg)
        self.assertEqual(result["evidence_age_days"], 30)
        self.assertEqual([p["owner"] for p in result["packets"]], list("debac"))
        self.assertEqual(result["unknown_releases"], ["c", "d", "e"])
        self.assertEqual(result["packets"][2]["release"], early)
        self.assertIsNone(plan([], {})["evidence_age_days"])

    def test_set_partition_and_urgent_override(self):
        rows = [card(i, original_release=dict(set=i, released_at="2000-01-01")) for i in "ab"]
        self.assertEqual(len(packets(plan(rows, {}))), 2)
        rows = [r | dict(urgent=True) for r in rows]
        self.assertEqual(len(packets(plan(rows, {}))), 1)

    def test_overlap_ancestor_casefold_and_hot_registry(self):
        rows = [card("a", write_paths=["Tests/A.py"], priority="P1"),
                card("b", write_paths=["tests/a.py"], owner="second"),
                card("c", write_paths=["TESTS"], owner="third"),
                card("d", write_paths=["Tests/aa.py"], owner="fourth"),
                card("e", write_paths=["quorune/compiler/P2_FACE_REGISTRY.py"])]
        result = plan(rows, {})
        self.assertEqual([p["oracle_ids"] for p in result["packets"]], [["a"], ["d"]])
        for p in result["backlog"]:
            self.assertEqual(p["reason"], "shared_write")
            self.assertIn(result["packets"][0]["packet_id"], p["after"])
        self.assertEqual(result["deferred"]["e"]["reason"], "hub_registry")

    def test_busy_protected_and_holds_dominate_acceptance(self):
        rows = [card("a"), card("b", write_paths=["tests"]), card("c", write_paths=["q/a"]),
                card("d"), card("E", owner="busy"), card("f", requires=["d"])]
        busy = [dict(owner="BUSY", oracle_ids=["A"], write_paths=["TESTS/file"])]
        result = plan(rows, dict(protected_paths=["Q"]), busy=busy, accepted=["D"], held=["d"])
        self.assertFalse(packets(result))
        self.assertEqual([result["deferred"][k]["reason"] for k in "abcdef"],
                         ["busy_id", "busy_write", "protected_write", "held", "busy_owner",
                          "prerequisites"])

    def test_dedup_eligibility_and_unqualified_completion(self):
        rows = [card("A"), card("a", eligible=False), card("b", classification="complete",
                source_qualified=False), card("c", requires=["B"]), card("d"), card("D", owner="z")]
        result = plan(rows, {})
        self.assertFalse(packets(result))
        self.assertEqual(result["deferred"]["d"]["reason"], "conflicting_evidence")
        self.assertEqual(result["deferred"]["c"]["missing"], ["b"])

    def test_prerequisite_inheritance_cycles_and_qualification(self):
        rows = [card("a", priority="P1", requires=["b"]), card("b", requires=["c"]),
                card("c"), card("d", requires=["e"]), card("e", requires=["d"])]
        result = plan(rows, {"proven_routes": ["route"]})
        self.assertEqual(result["packets"][0]["oracle_ids"], ["c"])
        self.assertEqual(result["packets"][0]["priority"], "P1")
        self.assertFalse(result["packets"][0]["canary"])
        self.assertEqual(set(result["deferred"]), set("abde"))
        self.assertEqual(plan(rows, {}, accepted=["c"])["packets"][0]["oracle_ids"], ["b"])

    def test_invalid_source_limits_and_paths(self):
        with self.assertRaises(ValueError):
            plan([card("a"), card("b", source="b"*40)], {})
        for cfg in ({"packet_size": True}, {"rounds": 1}, {"low_water": 12}):
            with self.assertRaises(ValueError):
                plan([], cfg)
        for path in ("C:/x", "../x", "x//y", "AUX", ".Git/config", "a*/b", "a\\b", "a/."):
            with self.assertRaises(ValueError):
                plan([card("a", write_paths=[path])], {})

    def test_unknown_product_date_and_claim_partition(self):
        result = plan([card("a", priority="P2", precons=[dict(precon_id="a", release_date="2023")]),
                       card("b", priority="P2", owner="other", released_at="2022-07-12")], {})
        self.assertEqual(result["undated_precons"], ["a"])
        self.assertEqual(result["packets"][0]["oracle_ids"], ["b"])
        self.assertEqual(result["write_owners"], {"src/a.py": "owner", "src/b.py": "other"})

    def test_ready_backlog_deferred_partition_at_scale(self):
        rows = [card(str(i), owner=f"o{i%47}", route=f"r{i%3}", write_paths=[f"f/{i%37}"],
                     eligible=bool(i%9), age_minutes=i%99) for i in range(1000)]
        result = plan(rows, {}, held=["9", "45"], accepted=["21"])
        ids = [i for p in packets(result) for i in p["oracle_ids"]]
        self.assertCountEqual(ids + list(result["deferred"]), [r["oracle_id"] for r in rows])
        writes = [w for p in result["packets"] for w in p["write_paths"]]
        self.assertEqual(len(writes), len(set(writes)))

    @unittest.skipUnless(os.getenv("FLOW_QUEUE_DB"), "supply the pinned immutable SQLite file")
    def test_local_catalog(self):
        db = os.environ["FLOW_QUEUE_DB"]
        sha = "0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813"
        with self.assertRaises(ValueError):
            original_releases(db, "0"*64)
        self.assertEqual(original_releases(db, sha), {})  # compact raw_json projection
        if bulk := os.getenv("FLOW_QUEUE_PRINTINGS"):
            pin = "6fc1d715f0a91e7ddaa3eb2206ace62c18d9aea1df4e83d206b5f7c38a5896e1"
            mapping = original_releases(db, sha, bulk=bulk, bulk_sha256=pin)
            self.assertEqual(len(mapping), 39196)
            oid = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
            self.assertEqual(mapping[oid], dict(set="lea", released_at="1993-08-05"))
            result = plan([card(oid)], dict(original_releases=mapping))
            self.assertEqual(result["packets"][0]["release"], mapping[oid])


if __name__ == "__main__":
    unittest.main()
