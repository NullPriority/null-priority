"""Synthetic guard fixtures only: no game imports, card implementation or gameplay tests."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

import campaign_guard as guard


A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
FOREIGN = "33333333-3333-4333-8333-333333333333"


class Fixture:
    def __init__(self, root):
        self.root = root
        self.target = {"commit": "a" * 40, "tree": "b" * 40, "inputs_sha256": "c" * 64,
                       "diff_sha256": "d" * 64, "profile": "commander_review"}
        self.base = {"schema": 2, "run_id": "synthetic-run", "controller_id": "hub",
                     "candidate": self.target}
        self.plan = {**self.base, "author_ids": ["worker-a", "worker-b", "integrator"],
                     "cohort_id": "cohort-1", "included_ids": [A], "selected_attempts": {"batch-a": "attempt-a"},
                     "jobs": [{"job_id": "focused", "required_selectors": ["game::draw", "game::life"]},
                              {"job_id": "shared", "required_selectors": ["shared::gate"]}],
                     "reviewer_route": {"provider": "openai", "model_id": "gpt-6.3-astra", "effort": "medium"},
                     "historical_accepted_ids": [], "cards": []}
        for key, worker, clauses, selectors in [(A, "worker-a", ["face:draw", "face:life"], ["game::draw", "game::life"]),
                                                 (B, "worker-b", ["face:blocked"], ["game::blocked"])]:
            self.plan["cards"].append({"oracle_id": key, "worker_id": worker, "source_sha256": "e" * 64,
                                       "binding_kind": "generated", "material_clauses": clauses,
                                       "required_tests": selectors})
        self.assignment = {"schema": 2, "run_id": "synthetic-run", "controller_id": "hub",
                           "cards": copy.deepcopy(self.plan["cards"]), "shared_jobs": [copy.deepcopy(self.plan["jobs"][1])],
                           "batches": [{"batch_id": "batch-" + label, "worker_id": "worker-" + label,
                                        "oracle_ids": [key], "write_paths": ["owners/" + label + ".py"]}
                                       for label, key in (("a", A), ("b", B))]}
        self.dispatch()
        self.submissions = {"schema": 2, "run_id": "synthetic-run", "assignment_sha256": self.assignment_ref["sha256"],
                            "current_attempts": {"batch-a": "attempt-a", "batch-b": "attempt-b"}, "cards": [
            {"oracle_id": A, "worker_id": "worker-a", "attempt_id": "attempt-a", "status": "submitted"},
            {"oracle_id": B, "worker_id": "worker-b", "attempt_id": "attempt-b", "status": "blocked", "reason": "unresolved production owner"}]}
        gate_report = self.ref("gates.txt", b"Synthetic combined gate report; this is not gameplay evidence.\n")
        clauses = {c: {"owner": "existing.owner", "source_ref": c, "expected_result": "source-derived fixture expectation",
                       "witnesses": [t]} for c, t in zip(self.plan["cards"][0]["material_clauses"], ["game::draw", "game::life"])}
        self.job = {"job_id": "focused", "execution_id": "execution-focused-1", "command": ["python", "synthetic_fixture"],
                      "finished": True, "exit_code": 0, "observed_before": copy.deepcopy(self.target),
                      "observed_after": copy.deepcopy(self.target), "collected": ["game::draw", "game::life"],
                      "requested_selectors": ["game::draw", "game::life"],
                      "outcomes": {"game::draw": "passed", "game::life": "passed"},
                      "log": self.ref("execution.log", b"Synthetic execution transcript.\n"),
                      "raw_report": self.ref("framework.json", {"synthetic": True, "tests": 2})}
        self.shared_job = {**copy.deepcopy(self.job), "job_id": "shared", "execution_id": "execution-shared-1",
                           "requested_selectors": ["shared::gate"], "collected": ["shared::gate"], "outcomes": {"shared::gate": "passed"}}
        self.tests = {**copy.deepcopy(self.base), "jobs": [self.job, self.shared_job],
                      "cards": [{"oracle_id": A, "source_sha256": "e" * 64, "clauses": clauses, "job_ids": ["focused", "shared"],
                                 "binding": {"kind": "generated", "count": 2, "explanation": "ordinary registered dispatch"},
                                 "gates": {name: {"outcome": "passed", "job_id": "shared", "report": gate_report} for name in guard.GATES}}]}
        self.review = {**copy.deepcopy(self.base), "reviewer_id": "reviewer", "verdict": "accept",
                       "invocation_id": "synthetic-review-call",
                       "full_diff_sha256": self.target["diff_sha256"],
                       "note": self.ref("review.md", b"Synthetic review of all planned clauses and the integrated diff.\n"),
                       "cards": [{"oracle_id": A, "clause_ids": ["face:draw", "face:life"]}]}
        self.runtime = {"candidate": copy.deepcopy(self.target), "schema": 2, "run_id": "synthetic-run", "controller_id": "hub", "agent_id": "reviewer",
                        "invocation_id": "synthetic-review-call",
                        "raw_observation": self.ref("raw-runtime.json", {"synthetic": True, "invocation": "synthetic-review-call"}),
                        **self.plan["reviewer_route"]}

    def ref(self, name, value):
        data = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True).encode()
        (self.root / name).write_bytes(data)
        return {"path": name, "sha256": guard.digest(data)}

    def dispatch(self):
        self.assignment_ref = self.ref("assignment.json", self.assignment)
        self.plan["assignment_sha256"] = self.assignment_ref["sha256"]
        self.plan_ref = self.ref("plan.json", self.plan)
        if hasattr(self, "submissions"):
            self.submissions["assignment_sha256"] = self.assignment_ref["sha256"]

    def seal(self):
        self.plan_ref = self.ref("plan.json", self.plan)
        for value in (self.tests, self.review, self.runtime):
            value["plan_sha256"] = self.plan_ref["sha256"]
            value.setdefault("cohort_id", self.plan["cohort_id"])
        return {**copy.deepcopy(self.base), "cohort_id": self.plan["cohort_id"], "plan_sha256": self.plan_ref["sha256"],
                "tests": self.ref("tests.json", self.tests),
                "review": self.ref("review.json", self.review), "runtime": self.ref("runtime.json", self.runtime)}

    def run(self, target=True):
        return self.reconcile(self.seal(), self.target if target is True else target)

    def reconcile(self, observations, target=None):
        return guard.reconcile(self.plan, self.submissions, observations, self.root, target,
                               assignment=self.assignment, assignment_sha256=self.assignment_ref["sha256"],
                               plan_sha256=self.plan_ref["sha256"])

    def wave(self, included_batches, start_batch=0):
        card_template, test_template = copy.deepcopy(self.plan["cards"][0]), copy.deepcopy(self.tests["cards"][0])
        self.plan.update(cards=[], included_ids=[], selected_attempts={}, author_ids=["integrator"],
                         cohort_id=f"cohort-{start_batch}-{included_batches}")
        self.assignment["batches"] = []
        self.submissions.update(cards=[], current_attempts={})
        self.tests["cards"], self.review["cards"], selectors = [], [], []
        for batch in range(12):
            batch_id, worker, attempt = f"batch-{batch}", f"worker-{batch}", f"attempt-{batch}-1"
            included = start_batch <= batch < start_batch + included_batches
            self.plan["author_ids"].append(worker)
            self.submissions["current_attempts"][batch_id] = attempt
            packet = {"batch_id": batch_id, "worker_id": worker, "oracle_ids": [], "write_paths": [f"owners/owner_{batch}.py"]}
            self.assignment["batches"].append(packet)
            if included:
                self.plan["selected_attempts"][batch_id] = attempt
            for offset in range(30):
                key = str(UUID(int=batch * 30 + offset + 1))
                card = {**copy.deepcopy(card_template), "oracle_id": key, "worker_id": worker,
                        "required_tests": [f"{key}::draw", f"{key}::life"]}
                self.plan["cards"].append(card)
                packet["oracle_ids"].append(key)
                self.submissions["cards"].append({"oracle_id": key, "worker_id": worker, "attempt_id": attempt,
                                                  "status": "submitted" if included else "pending"})
                if included:
                    self.plan["included_ids"].append(key)
                    selectors.extend(card["required_tests"])
                    test = {**copy.deepcopy(test_template), "oracle_id": key}
                    for clause, selector in zip(test["clauses"].values(), card["required_tests"]):
                        clause["witnesses"] = [selector]
                    self.tests["cards"].append(test)
                    self.review["cards"].append({"oracle_id": key, "clause_ids": card["material_clauses"][:]})
        self.assignment["cards"] = copy.deepcopy(self.plan["cards"])
        self.plan["jobs"][0]["required_selectors"] = selectors[:]
        self.job.update(requested_selectors=selectors[:], collected=selectors[:], outcomes={s: "passed" for s in selectors})
        for value in (self.tests, self.review, self.runtime):
            value["cohort_id"] = self.plan["cohort_id"]
        for value in (self.tests, self.review, self.runtime):
            value["candidate"] = copy.deepcopy(self.target)
        for job in self.tests["jobs"]:
            job.update(observed_before=copy.deepcopy(self.target), observed_after=copy.deepcopy(self.target),
                       execution_id=self.plan["cohort_id"] + "-" + job["job_id"])
        self.dispatch()


class CampaignGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fixture = Fixture(Path(self.temp.name))

    def state(self, result, key=A):
        counts = result["counts"]
        self.assertEqual(counts["assigned"], sum(counts[x] for x in ("accepted", "pending", "blocked", "rejected")))
        return next(row["state"] for row in result["rows"] if row["oracle_id"] == key)

    def rejected(self):
        result = self.fixture.run()
        self.assertEqual(self.state(result), "rejected")
        self.assertNotIn(A, result["accepted_at_candidate"])

    def test_accepted_and_blocked_example_conserves_roster(self):
        result = self.fixture.run()
        self.assertEqual(result["counts"], {"assigned": 2, "accepted": 1, "pending": 0, "blocked": 1, "rejected": 0})
        self.assertEqual(result["accepted_at_candidate"], [A])
        self.assertEqual(result["accepted_current_target"], [A])
        self.assertEqual(self.state(result, B), "blocked")
        self.assertFalse(result["complete"])
        # A worker may submit registry intent for the hub without writing repo files.
        self.fixture.assignment["batches"][0]["write_paths"] = []
        self.fixture.dispatch()
        intent_only = self.fixture.run()
        self.assertEqual(intent_only["accepted_current_target"], [A])
        self.assertFalse(intent_only["complete"])

    def test_missing_assigned_id_stays_pending(self):
        self.fixture.submissions["cards"].pop()
        self.assertEqual(self.state(self.fixture.run(), B), "pending")

    def test_duplicate_submission_rejects_candidate_and_preserves_rows(self):
        self.fixture.submissions["cards"].append(copy.deepcopy(self.fixture.submissions["cards"][0]))
        self.rejected()

    def test_foreign_id_is_reported_and_never_counted(self):
        self.fixture.submissions["cards"].append({"oracle_id": FOREIGN, "worker_id": "stranger", "status": "submitted"})
        result = self.fixture.run()
        self.assertTrue(result["errors"])
        self.assertEqual(result["counts"]["assigned"], 2)
        self.assertEqual(result["accepted_at_candidate"], [])
        self.assertEqual(result["accepted_current_target"], [])
        self.assertNotIn(FOREIGN, result["accepted_at_candidate"])

    def test_malformed_foreign_uuid_preserves_roster_and_missing_pending(self):
        self.fixture.submissions["cards"][0]["oracle_id"] = "not-a-uuid"
        result = self.fixture.run()
        self.assertEqual(result["counts"], {"assigned": 2, "accepted": 0, "pending": 1, "blocked": 1, "rejected": 0})
        self.assertEqual(self.state(result), "pending")
        self.assertEqual(self.state(result, B), "blocked")
        self.assertTrue(result["errors"])
        self.assertFalse(result["complete"])

    def test_non_object_submissions_preserve_every_assigned_row(self):
        self.fixture.submissions["cards"] = [None, A, ["unexpected"]]
        result = self.fixture.run()
        self.assertEqual(result["counts"], {"assigned": 2, "accepted": 0, "pending": 2, "blocked": 0, "rejected": 0})
        self.assertEqual({row["oracle_id"] for row in result["rows"]}, {A, B})
        self.assertEqual(len(result["errors"]), 3)
        self.assertFalse(result["complete"])

    def test_boolean_submission_schema_is_not_version_two(self):
        self.fixture.submissions["schema"] = True
        with self.assertRaisesRegex(guard.GuardError, "submission envelope"):
            self.fixture.run()

    def test_candidate_profile_must_be_commander_review(self):
        self.fixture.plan["candidate"]["profile"] = "diagnostic_only"
        with self.assertRaisesRegex(guard.GuardError, "profile must be commander_review"):
            self.fixture.run()

    def test_duplicate_plan_id_is_invalid(self):
        self.fixture.plan["cards"].append(copy.deepcopy(self.fixture.plan["cards"][0]))
        with self.assertRaises(guard.GuardError):
            self.fixture.run()

    def test_final_plan_cannot_drop_a_dispatch_id(self):
        self.fixture.plan["cards"].pop()
        with self.assertRaisesRegex(guard.GuardError, "dropped or added"):
            self.fixture.run()

    def test_final_plan_cannot_shorten_dispatch_clauses_or_selectors(self):
        for field in ("material_clauses", "required_tests"):
            with self.subTest(field=field):
                original = self.fixture.plan["cards"][0][field][:]
                self.fixture.plan["cards"][0][field].pop()
                with self.assertRaisesRegex(guard.GuardError, "changed dispatch"):
                    self.fixture.run()
                self.fixture.plan["cards"][0][field] = original

    def test_final_plan_cannot_change_dispatch_source_or_assignment_link(self):
        self.fixture.plan["cards"][0]["source_sha256"] = "f" * 64
        with self.assertRaisesRegex(guard.GuardError, "changed dispatch"):
            self.fixture.run()
        self.fixture.plan["cards"][0]["source_sha256"] = "e" * 64
        self.fixture.plan["assignment_sha256"] = "f" * 64
        with self.assertRaisesRegex(guard.GuardError, "not linked"):
            self.fixture.run()

    def test_worker_cannot_promote_itself(self):
        self.fixture.submissions["cards"][0]["status"] = "accepted"
        self.rejected()

    def test_skipped_and_deferred_are_preserved_even_with_passing_evidence(self):
        for disposition in ("skipped", "deferred", "blocked"):
            with self.subTest(disposition=disposition):
                self.fixture.submissions["cards"][0].update(status=disposition, reason="explicit unresolved clause")
                result = self.fixture.run()
                self.assertEqual(self.state(result), "blocked")
                self.assertEqual(result["rows"][0]["disposition"], disposition)
                self.assertNotIn(A, result["accepted_at_candidate"])

    def test_missing_material_clause_rejects(self):
        del self.fixture.tests["cards"][0]["clauses"]["face:life"]
        self.rejected()

    def test_binding_explanation_is_required(self):
        del self.fixture.tests["cards"][0]["binding"]["explanation"]
        self.rejected()

    def test_zero_generated_bindings_rejects(self):
        self.fixture.tests["cards"][0]["binding"]["count"] = 0
        self.rejected()

    def test_explicit_vanilla_can_have_no_material_clauses_or_bindings(self):
        self.fixture.plan["cards"][0].update(binding_kind="vanilla", material_clauses=[])
        self.fixture.assignment["cards"][0].update(binding_kind="vanilla", material_clauses=[])
        self.fixture.dispatch()
        self.fixture.tests["cards"][0].update(clauses={}, binding={"kind": "vanilla", "count": 0, "explanation": "reviewed vanilla control"})
        self.fixture.review["cards"][0]["clause_ids"] = []
        self.assertEqual(self.state(self.fixture.run()), "accepted")

    def test_no_collected_tests_rejects(self):
        self.fixture.job.update(collected=[], outcomes={})
        self.rejected()

    def test_required_selector_cannot_skip_or_disappear(self):
        for outcome in ("skipped", "xfailed", "xpassed", "failed"):
            with self.subTest(outcome=outcome):
                self.fixture.job["outcomes"]["game::life"] = outcome
                self.rejected()
        del self.fixture.job["outcomes"]["game::life"]
        self.fixture.job["collected"].remove("game::life")
        self.rejected()

    def test_stale_candidate_and_input_identity_reject(self):
        for field, value in (("commit", "f" * 40), ("inputs_sha256", "f" * 64)):
            with self.subTest(field=field):
                original = self.fixture.tests["candidate"][field]
                self.fixture.tests["candidate"][field] = value
                self.rejected()
                self.fixture.tests["candidate"][field] = original

    def test_changed_source_during_execution_rejects(self):
        self.fixture.job["observed_after"]["tree"] = "f" * 40
        self.rejected()

    def test_failed_additional_test_cannot_be_hidden_by_exit_zero(self):
        self.fixture.job["collected"].append("shared::regression")
        for outcome in ("failed", "error"):
            with self.subTest(outcome=outcome):
                self.fixture.job["outcomes"]["shared::regression"] = outcome
                self.rejected()

    def test_worker_self_review_rejects(self):
        self.fixture.review["reviewer_id"] = "worker-a"
        self.fixture.runtime["agent_id"] = "worker-a"
        self.rejected()

    def test_runtime_from_other_review_invocation_rejects(self):
        self.fixture.runtime["invocation_id"] = "different-review-call"
        self.rejected()

    def test_missing_review_invocation_rejects(self):
        del self.fixture.review["invocation_id"]
        self.rejected()

    def test_wrong_actual_reviewer_effort_rejects(self):
        self.fixture.runtime["effort"] = "low"
        self.rejected()

    def test_gemini_review_requires_canonical_helium_high(self):
        for model, effort in (("not-helium", "high"), ("gemini-helium", "medium")):
            with self.subTest(model=model, effort=effort):
                self.fixture.plan["reviewer_route"] = {"provider": "gemini", "model_id": model, "effort": effort}
                with self.assertRaisesRegex(guard.GuardError, "canonical gemini-helium at high"):
                    self.fixture.run()

    def test_canonical_gemini_shape_alone_cannot_certify_without_native_proof(self):
        route = {"provider": "gemini", "model_id": "gemini-helium", "effort": "high"}
        self.fixture.plan["reviewer_route"] = route
        self.fixture.runtime.update(route)
        self.fixture.runtime["raw_observation"] = self.fixture.ref("raw-runtime.json", {
            "synthetic": True, "host_model_alias": "synthetic-host-helium-alias", "host_effort": "High"})
        guard.validate_reviewer_route(route)
        self.rejected()
        del self.fixture.runtime["raw_observation"]
        self.rejected()

    def test_missing_or_changed_artifact_rejects(self):
        observations = self.fixture.seal()
        (self.fixture.root / "framework.json").write_text("changed", encoding="utf-8")
        result = self.fixture.reconcile(observations)
        self.assertEqual(self.state(result), "rejected")
        (self.fixture.root / "framework.json").unlink()
        result = self.fixture.reconcile(observations)
        self.assertEqual(self.state(result), "rejected")

    def test_missing_production_gate_report_rejects(self):
        self.fixture.tests["cards"][0]["gates"]["binding"]["report"] = {"path": "missing.txt", "sha256": "a" * 64}
        self.rejected()

    def test_changed_current_target_preserves_only_checkpoint_claim(self):
        changed = {**self.fixture.target, "inputs_sha256": "f" * 64}
        result = self.fixture.run(changed)
        self.assertEqual(result["accepted_at_candidate"], [A])
        self.assertEqual(result["accepted_current_target"], [])
        self.assertFalse(result["current_target_matches"])
        self.assertEqual(self.fixture.run(None)["accepted_current_target"], [])

    def test_mismatched_target_cannot_produce_complete_exit_contract(self):
        self.fixture.plan["cards"].pop()
        self.fixture.assignment["cards"].pop()
        self.fixture.assignment["batches"].pop()
        del self.fixture.submissions["current_attempts"]["batch-b"]
        self.fixture.dispatch()
        self.fixture.submissions["cards"].pop()
        result = self.fixture.run({**self.fixture.target, "tree": "f" * 40})
        self.assertTrue(result["complete_at_candidate"])
        self.assertFalse(result["complete"])

    def test_historical_ids_do_not_inflate_new_acceptance_or_imply_net_gain(self):
        self.fixture.plan["historical_accepted_ids"] = [A, B]
        result = self.fixture.run()
        self.assertEqual(result["accepted_not_in_recorded_history"], [])
        self.assertEqual(result["historical_in_assignment_without_current_proof"], [B])
        self.assertIsNone(result["net_current_change"])

    def test_no_observations_leaves_submitted_work_pending(self):
        result = self.fixture.reconcile(None)
        self.assertEqual(self.state(result), "pending")

    def test_twelve_batches_rolling_90_120_and_final_360(self):
        self.fixture.wave(3)
        result_c = self.fixture.run()
        assignment_digest = self.fixture.assignment_ref["sha256"]
        self.assertEqual(result_c["counts"], {"assigned": 360, "accepted": 90, "pending": 270, "blocked": 0, "rejected": 0})
        self.assertTrue(result_c["cohort_complete_current_target"])
        self.assertFalse(result_c["complete_at_candidate"])
        self.fixture.plan["historical_accepted_ids"] = result_c["accepted_at_candidate"]
        self.fixture.target["commit"] = "f" * 40
        self.fixture.wave(4, start_batch=3)
        result_d = self.fixture.run()
        self.assertEqual(self.fixture.assignment_ref["sha256"], assignment_digest)
        self.assertEqual(len(result_d["rows"]), 360)
        self.assertEqual(len(result_d["accepted_current_target"]), 120)
        self.assertFalse(set(result_c["accepted_at_candidate"]) & set(result_d["accepted_current_target"]))
        self.assertEqual(result_d["historical_in_assignment_without_current_proof"], result_c["accepted_at_candidate"])
        self.fixture.wave(12)
        final = self.fixture.run()
        self.assertEqual(self.fixture.assignment_ref["sha256"], assignment_digest)
        self.assertTrue(final["complete"])
        self.assertEqual(final["counts"]["accepted"], 360)
        self.assertEqual(final["excluded_ids"], [])
        self.assertFalse(self.fixture.run(None)["complete"])

    def test_failed_included_card_withholds_entire_combined_candidate(self):
        self.fixture.wave(3)
        self.fixture.tests["cards"][-1]["binding"]["count"] = 0
        result = self.fixture.run()
        self.assertEqual(result["accepted_at_candidate"], [])
        self.assertEqual(result["accepted_current_target"], [])
        self.assertEqual(result["counts"], {"assigned": 360, "accepted": 0, "pending": 359, "blocked": 0, "rejected": 1})
        self.assertFalse(result["cohort_complete_at_candidate"])

    def test_partial_ownership_batch_cannot_form_a_cohort(self):
        self.fixture.wave(3)
        self.fixture.plan["included_ids"].pop()
        with self.assertRaisesRegex(guard.GuardError, "splits an ownership batch"):
            self.fixture.run()

    def test_global_malformed_submission_withholds_good_card(self):
        self.fixture.submissions["cards"].append(None)
        result = self.fixture.run()
        self.assertEqual(result["accepted_at_candidate"], [])
        self.assertEqual(self.state(result), "pending")
        self.assertTrue(result["errors"])

    def test_stale_selected_attempt_cannot_hide_new_failed_attempt(self):
        self.fixture.submissions["current_attempts"]["batch-a"] = "attempt-a-new"
        self.fixture.submissions["cards"][0].update(attempt_id="attempt-a-new", status="failed", reason="new attempt failed")
        result = self.fixture.run()
        self.assertEqual(result["accepted_current_target"], [])
        self.assertTrue(any("selected attempt is not current" in e for e in result["errors"]))
        self.fixture.plan["selected_attempts"]["batch-a"] = "attempt-a-new"
        self.assertEqual(self.fixture.run()["accepted_at_candidate"], [])

    def test_submission_from_wrong_attempt_rejects(self):
        self.fixture.submissions["cards"][0]["attempt_id"] = "older-attempt"
        self.rejected()

    def test_missing_duplicate_or_foreign_inclusion_is_invalid(self):
        for value in (None, [], [A, A], [A, FOREIGN]):
            with self.subTest(included_ids=value):
                self.fixture.plan["included_ids"] = value
                with self.assertRaises(guard.GuardError):
                    self.fixture.run()

    def test_missing_shared_job_or_selector_in_plan_is_invalid(self):
        shared = self.fixture.plan["jobs"].pop()
        with self.assertRaisesRegex(guard.GuardError, "omits shared job or selector"):
            self.fixture.run()
        self.fixture.plan["jobs"].append({**shared, "required_selectors": ["unrelated::check"]})
        with self.assertRaisesRegex(guard.GuardError, "omits shared job or selector"):
            self.fixture.run()

    def test_observed_jobs_must_cover_every_sealed_job(self):
        self.fixture.tests["jobs"].pop()
        self.rejected()

    def test_missing_job_identifiers_or_selectors_reject(self):
        original = copy.deepcopy(self.fixture.shared_job)
        for field in ("job_id", "execution_id", "requested_selectors", "collected", "outcomes"):
            with self.subTest(field=field):
                self.fixture.shared_job.clear()
                self.fixture.shared_job.update(copy.deepcopy(original))
                del self.fixture.shared_job[field]
                self.rejected()

    def test_shared_job_selector_must_execute_and_pass(self):
        self.fixture.shared_job.update(collected=["unrelated::check"], outcomes={"unrelated::check": "passed"})
        self.rejected()

    def test_duplicate_execution_ids_reject(self):
        self.fixture.shared_job["execution_id"] = self.fixture.job["execution_id"]
        self.rejected()

    def test_included_missing_disposition_withholds_siblings(self):
        self.fixture.wave(3)
        self.fixture.submissions["cards"].pop(0)
        result = self.fixture.run()
        self.assertEqual(result["counts"]["assigned"], 360)
        self.assertEqual(result["accepted_at_candidate"], [])

    def test_test_and_review_membership_is_exact(self):
        for record in (self.fixture.tests, self.fixture.review):
            original = copy.deepcopy(record["cards"])
            for replacement in ([], original + [{"oracle_id": B}]):
                with self.subTest(record="tests" if record is self.fixture.tests else "review", rows=len(replacement)):
                    record["cards"] = replacement
                    self.rejected()
            record["cards"] = original

    def test_wrong_plan_or_cohort_observation_rejects(self):
        observations = self.fixture.seal()
        observations["plan_sha256"] = "f" * 64
        self.assertEqual(self.fixture.reconcile(observations)["accepted_at_candidate"], [])
        self.fixture.review["cohort_id"] = "older-cohort"
        self.rejected()

    def test_overlapping_or_noncanonical_file_claims_reject(self):
        for path in ("owners/a.py", "OWNERS/A.PY", "owners", "owners/", "owners/*.py", "../b.py",
                     "/owners/b.py", "./owners/b.py", "owners//b.py", "owners/../b.py", "C:\\owners\\b.py",
                     "owners/a.py.", "owners/a.py ", "owners/a.py\x00", "owners/\nb.py"):
            with self.subTest(path=path):
                self.fixture.assignment["batches"][1]["write_paths"] = [path]
                self.fixture.dispatch()
                with self.assertRaises(guard.GuardError):
                    self.fixture.run()

    def test_batch_partition_cannot_omit_a_wave_card(self):
        self.fixture.assignment["batches"].pop()
        self.fixture.dispatch()
        with self.assertRaisesRegex(guard.GuardError, "partition the whole wave"):
            self.fixture.run()

    def test_legacy_schema_is_history_only(self):
        self.fixture.plan["schema"] = 1
        with self.assertRaisesRegex(guard.GuardError, "unsupported plan schema"):
            self.fixture.run()

    def test_claude_review_requires_resolved_opus_route_and_matching_runtime(self):
        route = {"provider": "claude", "family": "opus", "model_id": "synthetic-resolved-opus", "effort": "runtime_default"}
        self.fixture.plan["reviewer_route"] = route.copy()
        self.fixture.runtime.update(route)
        self.assertEqual(self.state(self.fixture.run()), "accepted")
        self.fixture.runtime["family"] = "sonnet"
        self.rejected()
        self.fixture.runtime.update(route)
        self.fixture.plan["reviewer_route"]["model_id"] = "opus"
        with self.assertRaisesRegex(guard.GuardError, "resolved model ID"):
            self.fixture.run()
        self.fixture.plan["reviewer_route"]["model_id"] = " opus "
        with self.assertRaisesRegex(guard.GuardError, "unnormalized reviewer route"):
            self.fixture.run()

    def test_unknown_reviewer_provider_is_not_a_fallback(self):
        self.fixture.plan["reviewer_route"]["provider"] = "unknown"
        with self.assertRaises(guard.GuardError):
            self.fixture.run()

    def test_artifact_escape_is_rejected(self):
        self.fixture.job["log"] = {"path": "../outside.log", "sha256": "a" * 64}
        self.rejected()

    def test_duplicate_json_keys_are_rejected(self):
        with self.assertRaises(guard.GuardError):
            guard.decode(b'{"schema":1,"schema":1}')

    def test_cli_seals_are_required_and_read_only(self):
        observations = self.fixture.seal()
        plan_ref = self.fixture.ref("plan.json", self.fixture.plan)
        sub_ref = self.fixture.ref("submissions.json", self.fixture.submissions)
        obs_ref = self.fixture.ref("observations.json", observations)
        target_ref = self.fixture.ref("target.json", self.fixture.target)
        args = ["--assignment", str(self.fixture.root / self.fixture.assignment_ref["path"]),
                "--assignment-sha256", self.fixture.assignment_ref["sha256"],
                "--plan", str(self.fixture.root / plan_ref["path"]), "--plan-sha256", plan_ref["sha256"],
                "--submissions", str(self.fixture.root / sub_ref["path"]), "--evidence-root", str(self.fixture.root),
                "--observations", str(self.fixture.root / obs_ref["path"]), "--observations-sha256", obs_ref["sha256"],
                "--current-target", str(self.fixture.root / target_ref["path"]), "--current-target-sha256", target_ref["sha256"]]
        before = {p.name: p.read_bytes() for p in self.fixture.root.iterdir()}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(guard.main(args), 1)
        self.assertEqual(json.loads(output.getvalue())["accepted_current_target"], [A])
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.fixture.root.iterdir()})
        args[args.index("--plan-sha256") + 1] = "f" * 64
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(guard.main(args), 2)


if __name__ == "__main__":
    unittest.main()
