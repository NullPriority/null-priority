"""Synthetic scout snapshots only. No authority, leases or campaign writes."""
import unittest
from copy import deepcopy

from portfolios import prepare


def card(key, **fields):
    row = dict(oracle_id=key, source="a" * 40, owner="owner", route="route", priority="P3",
               eligible=True, source_qualified=True, write_paths=["src/" + key + ".py"])
    return row | fields


def plan(rows, proven=("route",), protected=(), **kwargs):
    policy = dict(portfolio_size=30, checkpoint_size=10)
    return prepare(rows, proven, protected, policy, **kwargs)


class PortfolioTests(unittest.TestCase):
    def test_successors_bound_checkpoints_keep_packet_and_only_claim_writes(self):
        rows = [card(f"c{i:02}", read_paths=["shared"], tests=["test.test_a"],
                     material_clauses=["ability"], hub_intents=["registry"]) for i in range(45)]
        before = deepcopy(rows)
        portfolios = plan(rows)["portfolios"]
        self.assertEqual([30, 15], [len(p["cards"]) for p in portfolios])
        self.assertEqual(rows, [row for p in portfolios for row in p["cards"]])
        self.assertEqual(portfolios, plan(list(reversed(rows)))["portfolios"])
        self.assertEqual(2, len({p["id"] for p in portfolios}))
        for p in portfolios:
            self.assertEqual(p["oracle_ids"], [k for cp in p["checkpoints"] for k in cp["ids"]])
            for cp in p["checkpoints"]:
                self.assertTrue(5 <= len(cp["ids"]) <= 10)
                self.assertEqual(["src/" + k + ".py" for k in cp["ids"]], cp["writes"])
        portfolios[0]["cards"][0]["tests"].clear()
        self.assertEqual(before, rows)

    def test_owner_route_queue_and_repair_boundaries_and_demand_order(self):
        rows = [card("other"), card("saved", priority="P1"),
                card("july", priority="P2", released_at="2026-07-01"),
                card("june", priority="P2", released_at="2026-06-01", owner="elsewhere"),
                card("fixture", fixtures=["suite"]), card("fix", classification="repair"),
                card("alternate", route="different"), card("queue", queue="native")]
        result = plan(rows, ["route", "different"])["portfolios"]
        self.assertEqual(len(rows), len(result))
        self.assertEqual(["saved", "july", "june", "fix"], [p["oracle_ids"][0] for p in result[:4]])
        self.assertTrue(result[3]["repair"])
        self.assertEqual("repair", result[3]["queue"])

    def test_successor_returns_to_rank_order(self):
        rows = [card(str(i), priority="P2", rank=i) for i in range(31)]
        rows.append(card("other", owner="independent", priority="P2", rank=19))
        result = plan(rows)["portfolios"]
        self.assertEqual(["0", "other", "30"], [p["oracle_ids"][0] for p in result])

    def test_checkpoint_target_does_not_force_two_tiny_batches(self):
        rows = [card(str(i)) for i in range(9)]
        result = prepare(rows, ["route"], [], dict(portfolio_size=30, checkpoint_size=5))
        self.assertEqual(1, len(result["portfolios"][0]["checkpoints"]))

    def test_shared_prerequisite_inherits_transitively_and_releases_only_on_acceptance(self):
        rows = [card("saved", priority="P1", requires=["common"]),
                card("consumer", requires=["common"]), card("common", requires=["base"]),
                card("base", owner="runtime", estimated_minutes=12), card("free", owner="other")]
        first = plan(rows)
        self.assertEqual([["base"], ["free"]], [p["oracle_ids"] for p in first["portfolios"]])
        self.assertEqual(1, first["portfolios"][0]["priority"])
        self.assertTrue(first["portfolios"][0]["prerequisite"])
        base, common = first["blockers"]
        self.assertEqual((1, "runtime", 12), (base["priority"], base["owner"], base["estimated_minutes"]))
        self.assertEqual(["consumer", "saved"], common["ids"])
        second = plan(rows, accepted_ids=["base"])["portfolios"]
        self.assertEqual(["common"], second[0]["oracle_ids"])
        self.assertEqual(1, second[0]["priority"])
        third = plan(rows, accepted_ids=["base", "common"])
        self.assertFalse(third["blockers"])
        self.assertEqual(["saved"], third["portfolios"][0]["oracle_ids"])

    def test_cycle_hold_absent_and_unknown_do_not_block_independent_work(self):
        rows = [card("a", requires=["b"]), card("b", requires=["a"]),
                card("held", classification="complete"), card("waiting", requires=["held"]),
                card("missing", requires=["unknown"]), card("absent", classification="absent"),
                card("unknown_source", source_qualified=False), card("declined", eligible=False),
                card("free")]
        result = plan(rows, protected=["held"], accepted_ids=["held"])
        self.assertEqual([["free"]], [p["oracle_ids"] for p in result["portfolios"]])
        reasons = {b["id"]: b["reason"] for b in result["blockers"]}
        self.assertEqual("held", reasons["held"])
        self.assertEqual("unknown", reasons["unknown_source"])
        self.assertEqual("unknown", reasons["declined"])
        self.assertEqual("absent", reasons["absent"])
        self.assertEqual({"a", "b", "unknown"}, {k for k, v in reasons.items() if v == "prerequisite"})

    def test_one_canary_across_owners_and_priorities_until_qualified(self):
        rows = [card("second", route="novel"), card("third", route="novel"),
                card("first", priority="P1", route="novel", owner="specialist"), card("free")]
        result = plan(rows)
        self.assertEqual([["first"], ["free"]], [p["oracle_ids"] for p in result["portfolios"]])
        self.assertTrue(result["portfolios"][0]["canary"])
        self.assertEqual(["second", "third"], result["blockers"][0]["ids"])
        held = plan(rows, protected=["first"])
        self.assertEqual([["free"]], [p["oracle_ids"] for p in held["portfolios"]])
        unproved = plan(rows, accepted_ids=["first"])
        self.assertEqual([["free"]], [p["oracle_ids"] for p in unproved["portfolios"]])
        qualified = plan(rows, ["route", "novel"], accepted_ids=["first"])
        self.assertFalse(qualified["blockers"])
        self.assertIn(["second", "third"], [p["oracle_ids"] for p in qualified["portfolios"]])

    def test_missing_evidence_cannot_supply_or_unblock_work(self):
        rows = [card("supply"), card("foundation", classification="complete"),
                card("waiting", requires=["foundation"])]
        del rows[0]["eligible"]
        del rows[1]["source_qualified"]
        self.assertFalse(plan(rows)["portfolios"])
        rows[1]["source_qualified"] = True
        self.assertEqual([["waiting"]], [p["oracle_ids"] for p in plan(rows)["portfolios"]])

    def test_bad_source_duplicate_and_noncanonical_claims_rejected(self):
        for invalid in (card("a"), card("A"), card("b", source="b" * 40), card("b", source="abc"),
                        card("b", write_paths=["src/CON.py"]),
                        card("b", write_paths=["../x"]), card("b", priority="P0")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                plan([card("a"), invalid])
