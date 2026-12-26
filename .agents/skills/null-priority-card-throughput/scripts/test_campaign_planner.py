"""Pure planner regressions. No fixtures, clocks or process launches."""
from copy import deepcopy
import unittest

from campaign_planner import plan_campaign, plan_next


POLICY = dict(initial_authors=3, author_cap=6, available_authors=6, canary_size=1,
              proven_batch_target=10, proven_batch_max=20, cohort_target=60,
              ready_age_soft_limit_seconds=900, publication_interval_minutes=60,
              owner_lookahead_ids=40, idle_coalesce_max_seconds=600, generation_mode="unknown",
              ready_service_high_cycles=1.0, ready_service_low_cycles=0.5,
              progress_interval_seconds=1800, coalesce_in_successor=True, completion_reserve_seconds=0,
              max_heavy_producers=1, runtime={"available": True})


def family(owner, size, **changes):
    return [dict(dict(oracle_id=f"{owner}-{i:03}", priority="P2", owner=owner,
                      route="known", write_paths=[f"rules/{owner}.py"]), **changes)
            for i in range(size)]


def seal(owner, size=10, **changes):
    return dict(dict(batch_id="batch-" + owner, owner=owner, route="known",
                     write_paths=[f"rules/{owner}.py"], status="ready",
                     oracle_ids=[r["oracle_id"] for r in family(owner, size)]), **changes)


def plan(cards=(), handoffs=(), *, policy=None, **request):
    request.setdefault("proven_routes", ["known"])
    return plan_campaign(dict(cards=list(cards), handoffs=list(handoffs), **request),
                         dict(POLICY, **(policy or {})))


class CampaignPlannerTests(unittest.TestCase):
    def test_group_order_is_stable_and_inputs_survive(self):
        cards = family("milling", 32) + family("copy", 11)
        saved = deepcopy(cards)
        first = plan(cards)
        self.assertEqual(first, plan(reversed(cards)))
        self.assertEqual([11, 32], [len(p["oracle_ids"]) for p in first["portfolios"]])
        self.assertEqual([11, 10], [len(p["oracle_ids"]) for p in first["handoffs"]])
        self.assertEqual(22, len(first["deferred"]))
        self.assertEqual("empty", first["generation_epoch"]["reason"])
        first["handoffs"][0]["oracle_ids"].clear()
        self.assertEqual(saved, cards)

    def test_capacity_ramp_and_external_slots(self):
        cards = [r for owner in "abcdefgh" for r in family(owner, 10)]
        self.assertEqual(3, len(plan(cards)["handoffs"]))
        metric = dict(qualified=True, first_pass_improved=True, stable_inputs=True,
                      downstream_draining=True, clean_handoffs=30)
        state = {}
        for i, expected in enumerate((4, 5, 6, 6)):
            request = dict(cards=cards, prior_state=state, proven_routes=["known"],
                           metrics=dict(metric, observation_id=str(i)))
            response = plan_next(request, POLICY, 0)
            self.assertEqual(expected, len(response["plan"]["handoffs"]))
            state = response["state"]
        self.assertEqual(2, len(plan(cards, policy={"available_authors": 2},
                                     prior_state=state, metrics=metric)["handoffs"]))
        self.assertEqual([], plan(cards, policy={"available_authors": 0})["handoffs"])
        self.assertEqual([], plan(cards, policy={"initial_authors": 0, "author_cap": 0,
                                                "available_authors": 0})["handoffs"])

    def test_both_downstream_limits_bound_dispatch(self):
        cards = family("a", 16) + family("b", 16)
        for key in ("review_capacity", "verification_capacity"):
            with self.subTest(key=key):
                self.assertEqual([], plan(cards, metrics={key: 0})["handoffs"])
                result = plan(cards, [seal("c", 6)], metrics={key: 14})
                self.assertEqual([8], [len(p["oracle_ids"]) for p in result["handoffs"]])

    def test_blockers_inherit_priority_and_never_run_beside_their_consumers(self):
        cards = (family("source", 1, priority="P3") + family("unrelated", 5)
                 + family("consumer", 3, priority="P1", requires=["source-000"]))
        first = plan(cards)
        self.assertEqual(("source", "P1"),
                         (first["handoffs"][0]["owner"], first["handoffs"][0]["priority"]))
        self.assertEqual(["source-000"], first["deferred"]["consumer-000"]["missing"])
        later = plan(cards, accepted_ids=["source-000"])
        self.assertEqual("consumer", later["handoffs"][0]["owner"])
        self.assertNotIn("source-000", later["deferred"])
        cycle = family("a", 1, requires=["b-000"]) + family("b", 1, requires=["a-000"])
        self.assertEqual([], plan(cycle)["handoffs"])

    def test_one_canary_per_unproven_route_until_qualified(self):
        cards = family("a", 12, route="new") + family("b", 9, route="new")
        first, = plan(cards)["handoffs"]
        self.assertEqual(("canary", 1), (first["kind"], len(first["oracle_ids"])))
        accepted = seal("a", 3, route="new", status="accepted")
        self.assertEqual([], plan(cards, [accepted])["handoffs"])
        resumed = plan(cards, [accepted], proven_routes=["new"])
        self.assertEqual(2, len(resumed["handoffs"]))
        self.assertEqual(["batch-a"], resumed["handoffs"][0]["predecessors"])

    def test_singletons_need_a_reason_and_an_existing_seal_is_atomic(self):
        self.assertEqual([], plan(family("a", 1))["handoffs"])
        for change in ({"repair": True}, {"age_minutes": 30}, {"route": "pilot"}):
            self.assertEqual(1, len(plan(family("a", 1, **change))["handoffs"]))
        old = seal("a", 27, receipt={"digest": "unchanged"}, age_minutes=60)
        result = plan(family("a", 40), [old], metrics={"review_capacity": 15})
        self.assertEqual([old], result["preserved_handoffs"])
        self.assertEqual(27, result["generation_epoch"]["card_count"])
        self.assertFalse(result["handoffs"])
        result["preserved_handoffs"][0]["receipt"].clear()
        self.assertEqual("unchanged", old["receipt"]["digest"])

    def test_case_folded_and_ancestor_claims_serialize_without_global_wait(self):
        active = seal("z", status="running", write_paths=["Rules/Shared"])
        cards = (family("a", 10, write_paths=["rules/shared/handler.py"])
                 + family("b", 10, write_paths=["rules/SHARED"])
                 + family("z", 12, write_paths=[]) + family("c", 3))
        result = plan(cards, [active])
        self.assertEqual(["c"], [row["owner"] for row in result["handoffs"]])
        self.assertEqual("write_conflict", result["deferred"]["a-000"]["reason"])
        self.assertEqual("owner_busy", result["deferred"]["z-010"]["reason"])
        simultaneous = family("a", 5) + family("b", 5, write_paths=["RULES/A.PY"])
        self.assertEqual(1, len(plan(simultaneous)["handoffs"]))

    def test_coalesces_ready_seals_and_keeps_the_busy_neighbor(self):
        rows = [seal("x"), seal("y"), seal("z", status="running")]
        result = plan(handoffs=rows)
        self.assertEqual(["batch-x", "batch-y"], result["generation_epoch"]["batch_ids"])
        self.assertEqual("first_delivery", result["generation_epoch"]["reason"])
        self.assertEqual(result["frozen_cohort"]["proposal"], result["generation_epoch"]["batch_ids"])
        for key in ("active_epoch", "frozen_cohort"):
            wait = plan(handoffs=rows, **{key: "in-progress"})
            self.assertEqual("observe", wait["generation_epoch"]["action"])
            self.assertFalse(wait["frozen_cohort"]["freeze_after_generation"])

    def test_generation_and_publication_are_independent(self):
        rows = [seal("a", 8), seal("b", 6)]
        measured = dict(clean_handoffs=2, generation_minutes=60, verification_minutes=9,
                        review_minutes=11, publication_age_minutes=62)
        result = plan(handoffs=rows, metrics=measured, publishable_cohort="verified")
        self.assertEqual("no_compatible_arrival", result["generation_epoch"]["reason"])
        self.assertEqual("review", result["publication"]["action"])
        limited = plan(handoffs=rows, metrics=dict(measured, minutes_left=80))
        self.assertEqual("deadline", limited["generation_epoch"]["reason"])
        self.assertEqual("wait", limited["publication"]["action"])
        old = plan(handoffs=[seal("a", 2, age_minutes=31)], metrics=measured)
        self.assertEqual("age", old["generation_epoch"]["reason"])

    def test_barrier_only_on_explicit_or_final_wave(self):
        prior = seal("a", 5, status="accepted")
        waiting = seal("b", 3, repair=True)
        held = seal("c", 5, status="held")
        self.assertEqual("repair", plan(handoffs=[waiting, held])["generation_epoch"]["reason"])
        for key in ("whole_wave", "final_wave"):
            result = plan(handoffs=[waiting, held], **{key: True})
            self.assertEqual("incomplete_wave", result["generation_epoch"]["reason"])
            ready = plan(handoffs=[prior, waiting], **{key: True})
            self.assertEqual(8, ready["generation_epoch"]["card_count"])
            self.assertTrue(ready["frozen_cohort"]["whole_wave"])

    def test_aged_seal_fits_before_younger_unrelated_work(self):
        younger = seal("a", priority="P1")
        older = seal("z", priority="P3", age_minutes=30)
        result = plan(handoffs=[younger, older], metrics={"verification_capacity": 10})
        self.assertEqual(["batch-z"], result["generation_epoch"]["batch_ids"])
        self.assertTrue(result["capacity"]["backpressure"])

    def test_canary_size_and_explicit_proven_singletons_are_independent(self):
        cards = family("a", 4, route="pilot") + family("b", 4)
        result = plan(cards, policy={"proven_batch_max": 1, "proven_batch_target": 1})
        self.assertEqual([1, 1], [len(b["oracle_ids"]) for b in result["handoffs"]])

    def test_unresolved_sealed_consumer_stays_out_of_foundation_epoch(self):
        consumer = seal("consumer", requires=["foundation-000"])
        foundation = seal("foundation", 1)
        result = plan(family("consumer", 10, requires=["foundation-000"]),
                      [consumer, foundation])
        self.assertEqual(["batch-foundation"], result["generation_epoch"]["batch_ids"])
        self.assertEqual("prerequisite", result["generation_epoch"]["reason"])
        self.assertEqual([consumer, foundation], result["preserved_handoffs"])

    def test_reject_bad_claims_and_ambiguous_rosters(self):
        for bad in ["../a", "rules//x", "C:/x", "a/*", "a/.", "/root", "a\\b"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan(family("a", 1, write_paths=[bad]))
        with self.assertRaises(ValueError):
            plan(family("a", 1) * 2)
        with self.assertRaises(ValueError):
            plan(handoffs=[seal("a"), seal("b", oracle_ids=["a-001"])])
        with self.assertRaises(ValueError):
            plan(metrics={"review_capacity": True})
        with self.assertRaises(ValueError):
            plan(metrics={"generation_minutes": float("nan")})



class PlannerDecisionTests(unittest.TestCase):
    def test_existing_ids_and_non_opportunities_are_not_reassigned(self):
        extras = [dict(oracle_id=kind, classification=kind)
                  for kind in ("unknown", "held", "absent", "special", "complete")]
        rows = family("active", 20) + family("demand", 7) + extras
        result = plan(rows, [seal("active", status="running")],
                      held_ids=["demand-000"], accepted_ids=["demand-001"])
        handoff, = result["handoffs"]
        self.assertEqual(5, len(handoff["oracle_ids"]))
        self.assertEqual("held", result["excluded"]["demand-000"])
        self.assertEqual("sealed", result["excluded"]["active-001"])
        for row in extras:
            self.assertEqual(row["classification"], result["excluded"][row["oracle_id"]])

    def test_priorities_owner_lookahead_and_shared_hub_intents(self):
        old = family("old", 70, released_at="2020-02-01", hub_intents=["registry"])
        new = family("new", 30, released_at="2026-01-01", hub_intents=["registry"])
        third = family("other", 20, priority="P3", hub_intents=["registry"])
        orders = plan(old + third + new)
        self.assertEqual(["new", "old", "other"], [h["owner"] for h in orders["handoffs"]])
        self.assertEqual([10, 10, 10], [len(h["oracle_ids"]) for h in orders["handoffs"]])
        self.assertEqual(40, len(orders["portfolios"][1]["oracle_ids"]))
        self.assertEqual(30, sum(v["reason"] == "lookahead" for v in orders["deferred"].values()))
        self.assertEqual("complete_family", plan(family("only", 1, family_complete=True))
                         ["handoffs"][0]["singleton_reason"])

    def test_same_file_advances_only_after_integration_acknowledgement(self):
        cards = family("a", 30)
        self.assertFalse(plan(cards, [seal("a")])["handoffs"])
        second, = plan(cards, [seal("a", integrated=True)])["handoffs"]
        self.assertEqual(["batch-a"], second["predecessors"])
        self.assertEqual("a-010", second["oracle_ids"][0])
        other = family("b", 4, write_paths=["rules/A.py"])
        self.assertFalse(plan(other, [seal("a", integrated=True)])["handoffs"])

    def test_required_canary_branches_are_distinct(self):
        rows = family("a", 5, route="new", mandatory_branch="one")
        rows[-1]["mandatory_branch"] = "two"
        first, = plan(rows, policy={"canary_size": 3})["handoffs"]
        self.assertEqual(["a-000", "a-004"], first["oracle_ids"])

    def test_identical_snapshot_does_not_reissue_work(self):
        snapshot = dict(cards=family("x", 12), proven_routes=["known"], source="s")
        first = plan_next(snapshot, POLICY, 5)
        action, = first["actions"]
        self.assertEqual("PROPOSE_HANDOFF", action["kind"])
        snapshot["prior_state"] = first["state"]
        second = plan_next(snapshot, POLICY, 6)
        self.assertFalse(second["actions"])
        self.assertEqual(first["state"], second["state"])

    def test_backpressure_requires_two_distinct_low_observations(self):
        request = dict(cards=family("x", 10), proven_routes=["known"])
        for level, sample, paused in [(1.1, 1, True), (.6, 2, True), (.3, 3, True),
                                       (.3, 3, True), (.2, 4, False)]:
            request["metrics"] = dict(ready_service_cycles=level, observation_id=sample)
            result = plan_next(request, POLICY, 10)
            self.assertEqual(paused, result["state"]["paused"])
            self.assertEqual(not paused, bool(result["plan"]["handoffs"]))
            request["prior_state"] = result["state"]
        for key in ("review_available", "native_available", "stable_inputs"):
            self.assertFalse(plan(request["cards"], metrics={key: False})["handoffs"])
        self.assertFalse(plan(request["cards"], policy={"runtime": {"available": False}})["handoffs"])

    def test_cold_wait_requires_a_compatible_named_arrival_and_expires(self):
        rows = [seal("a", ready_since=100, compatible_key="key", integrated=True),
                seal("b", status="running", compatible_key="key")]
        arrival = dict(batch_id="batch-b", compatible_key="key", eta=240, expires_at=400,
                       incremental_ids=6, extra_cost_seconds=5)
        req = dict(cards=[], handoffs=rows, arrival=arrival,
                   metrics=dict(clean_handoffs=6, generation_minutes=60, generation_mode="cold"))
        first = plan_next(req, POLICY, 110)
        self.assertEqual("coalesce", first["reasons"][-1])
        self.assertEqual(240, first["state"]["expires_at"])
        later = dict(req, prior_state=first["state"], arrival=dict(arrival, eta=350))
        self.assertEqual("ASSEMBLE", plan_next(later, POLICY, 241)["actions"][0]["kind"])
        for change in ({"compatible_key": "other"}, {"batch_id": "unknown"},
                       {"extra_cost_seconds": 3600}, {"incremental_ids": 0}):
            result = plan_next(dict(req, arrival=dict(arrival, **change)), POLICY, 110)
            self.assertEqual("no_compatible_arrival", result["reasons"][-1])
        warm = dict(req, metrics=dict(req["metrics"], generation_mode="cached"))
        self.assertEqual("ASSEMBLE", plan_next(warm, POLICY, 110)["actions"][0]["kind"])

    def test_dag_cost_and_deadline_reserve(self):
        samples = dict(generation=[40, 60], validation=[10], history=[20], tests=[60],
                       review=[40], hosted=[50])
        config = dict(POLICY, completion_reserve_seconds=20, deadline_utc="1970-01-01T00:03:30Z")
        request = dict(cards=family("a", 5), metrics={"stage_samples": samples},
                       handoffs=[seal("b", 5, integrated=True)])
        result = plan_next(request, config, "1970-01-01T00:00:00Z")
        self.assertEqual(190, result["estimates"]["expected_critical_path_seconds"])
        self.assertEqual(2, result["estimates"]["stages"]["generation"]["samples"])
        self.assertIn("deadline", result["reasons"])
        self.assertEqual([], result["plan"]["handoffs"])
        self.assertEqual("ASSEMBLE", result["actions"][0]["kind"])
        unknown = plan_next({"cards": family("x", 3)}, dict(POLICY, max_output_tokens=10), 0)
        self.assertIn("output_tokens", unknown["unknowns"])
        self.assertFalse(unknown["actions"])

    def test_one_shared_epoch_and_one_live_successor(self):
        rows = [seal(x, integrated=True, tests=["shared", x], generated_owners=["corpus"])
                for x in "abc"]
        result = plan_next(dict(cards=[], handoffs=rows), POLICY, 0)
        epoch, = result["actions"]
        self.assertEqual("ASSEMBLE", epoch["kind"])
        self.assertEqual(["corpus"], epoch["obligations"]["generated_owners"])
        self.assertEqual(4, len(epoch["obligations"]["tests"]))
        request = dict(cards=[], frozen_cohort="active", handoffs=[seal("x", ready_since=0)],
                       hosted_active=True, publishable_cohort="next", metrics={"publication_age_minutes": 70})
        busy = plan_next(request, POLICY, 3600)
        self.assertEqual(["INTEGRATE_HANDOFF"], [a["kind"] for a in busy["actions"]])
        self.assertEqual("active", busy["state"]["age_exception"]["reason"])

    def test_owner_actions_are_receipt_bound_and_never_relabel(self):
        def decide(status, **more):
            row = dict(owner="corpus", key="exact-input", status=status, evidence_ref="receipt")
            generation = dict(source="s", owners=[row], **more)
            return plan_next(dict(cards=[], generation=generation), POLICY, 0)["actions"]

        for status, expected in [("running", "WAIT_FOR_EXISTING_OWNER"),
                                 ("missing", "GENERATE_MISSING_OWNER"),
                                 ("cached", "VALIDATE_OR_RESTORE_OWNER"),
                                 ("stale_envelope", "REFRESH_SOURCE_ENVELOPES"),
                                 ("current", "REFRESH_HISTORY")]:
            action, = decide(status)
            self.assertEqual(expected, action["kind"])
            self.assertIn("receipt", action["evidence_refs"])
        self.assertEqual([], decide("failed"))
        self.assertEqual("REFRESH_SOURCE_ENVELOPES", decide("current", history_ref="h")[0]["kind"])
        self.assertEqual("ASSEMBLE", decide("current", history_ref="h", envelopes_ref="e")[0]["kind"])
        self.assertEqual("READY_FOR_FINAL_GATE", decide("current", history_ref="h",
                         envelopes_ref="e", assembly_ref="a")[0]["kind"])


if __name__ == "__main__":
    unittest.main()
