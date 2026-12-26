#!/usr/bin/env python3
"""Read-only structural reconciliation, not a gameplay classifier or attestation.

The hub supplies independently pinned plan/observation digests. Its runtime adapter
must derive observations from real processes, reports and dispatch metadata. This
tool cannot authenticate a dishonest controller or infer semantic completeness.
It never runs commands, edits a queue, promotes registry flags or writes receipts.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from uuid import UUID

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from provider_adapter import validate_reviewer_route


GATES = {"source", "clauses", "binding", "readiness", "behavior", "decks"}
DISPOSITIONS = {"submitted", "pending", "blocked", "failed", "deferred", "skipped", "interrupted"}
SCHEMA = 2
CARD_FIELDS = {"oracle_id", "worker_id", "source_sha256", "binding_kind", "material_clauses", "required_tests"}


class GuardError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise GuardError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key: " + key)
        result[key] = value
    return result


def decode(data):
    value = json.loads(data, object_pairs_hook=unique_object)
    require(isinstance(value, dict), "JSON document must be an object")
    return value


def pinned(path, expected):
    data = Path(path).read_bytes()
    require(digest(data) == expected, "sealed digest mismatch: " + str(path))
    return decode(data)


def strings(value, label, allow_empty=False):
    require(isinstance(value, list), label + " must be a list")
    require(all(isinstance(v, str) and v.strip() for v in value), label + " contains empty/non-string values")
    require(len(value) == len(set(value)), label + " contains duplicates")
    require(allow_empty or value, label + " is empty")
    return set(value)


def oid(value):
    require(isinstance(value, str) and str(UUID(value)) == value, "Oracle ID must be canonical UUID")
    return value


def sha(value, size, label):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{" + str(size) + "}", value), label + " is invalid")


def candidate(value):
    require(isinstance(value, dict), "candidate must be an object")
    require(set(value) == {"commit", "tree", "inputs_sha256", "diff_sha256", "profile"}, "candidate fields differ")
    for key in ("commit", "tree"):
        sha(value[key], 40, key)
    for key in ("inputs_sha256", "diff_sha256"):
        sha(value[key], 64, key)
    require(value["profile"] == "commander_review", "candidate profile must be commander_review")


def indexed(rows, label):
    require(isinstance(rows, list), label + " must be a list")
    result = {}
    for row in rows:
        require(isinstance(row, dict), label + " contains a non-object")
        key = oid(row.get("oracle_id"))
        require(key not in result, label + " duplicate Oracle ID: " + key)
        result[key] = row
    return result


def artifact(root, ref, parse=False):
    require(isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "invalid artifact reference")
    relative = Path(ref["path"])
    require(not relative.is_absolute(), "artifact path must be relative")
    path = (root / relative).resolve()
    require(path.is_relative_to(root), "artifact escapes evidence directory")
    sha(ref["sha256"], 64, "artifact digest")
    data = path.read_bytes()
    require(data, "empty artifact: " + ref["path"])
    require(digest(data) == ref["sha256"], "artifact changed: " + ref["path"])
    return decode(data) if parse else data


def envelope(value, plan, with_candidate=True):
    require(type(value.get("schema")) is int and value["schema"] == SCHEMA, "unsupported schema")
    for key in ("run_id", "controller_id"):
        require(value.get(key) == plan[key], key + " differs from sealed plan")
    if with_candidate:
        require(value.get("candidate") == plan["candidate"], "stale exact candidate or input identity")


def jobs(rows, label):
    require(isinstance(rows, list) and rows, label + " must be a nonempty list")
    result = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"job_id", "required_selectors"}, "invalid planned job")
        key = row["job_id"]
        require(isinstance(key, str) and key.strip() and key not in result, "missing or duplicate logical job ID")
        result[key] = strings(row["required_selectors"], label + " required selectors")
    return result


def attempts(value, label):
    require(isinstance(value, dict), label + " must be an object")
    require(all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
                for k, v in value.items()), "invalid " + label)
    return value


def validate_plan(plan):
    require(type(plan.get("schema")) is int and plan["schema"] == SCHEMA, "unsupported plan schema")
    fields = {"schema", "run_id", "controller_id", "cohort_id", "assignment_sha256", "candidate", "cards",
              "author_ids", "reviewer_route", "included_ids", "selected_attempts", "jobs"}
    require(fields <= set(plan) <= fields | {"historical_accepted_ids"}, "plan fields differ")
    for key in ("run_id", "controller_id", "cohort_id"):
        require(isinstance(plan.get(key), str) and plan[key].strip(), "missing " + key)
    candidate(plan.get("candidate"))
    cards = indexed(plan.get("cards"), "plan")
    require(cards, "empty assigned plan")
    authors = strings(plan.get("author_ids"), "author_ids")
    try:
        validate_reviewer_route(plan.get("reviewer_route", {}))
    except ValueError as exc:
        raise GuardError(str(exc)) from exc
    for card in cards.values():
        require(set(card) == CARD_FIELDS, "plan card has missing or unknown fields")
        require(card.get("worker_id") in authors, "worker missing from author_ids")
        sha(card.get("source_sha256"), 64, "card source identity")
        require(card.get("binding_kind") in {"generated", "native", "vanilla"}, "invalid planned binding kind")
        strings(card.get("material_clauses"), "material_clauses", card["binding_kind"] != "generated")
        strings(card.get("required_tests"), "required_tests")
    historical = strings(plan.get("historical_accepted_ids", []), "historical IDs", True)
    for key in historical:
        oid(key)
    included = strings(plan.get("included_ids"), "included IDs")
    require(included <= set(cards), "included ID outside wave assignment")
    attempts(plan.get("selected_attempts"), "selected attempts")
    planned_jobs = jobs(plan.get("jobs"), "cohort jobs")
    required = set().union(*(set(cards[k]["required_tests"]) for k in included))
    require(required <= set().union(*planned_jobs.values()), "planned jobs omit card selectors")
    return cards, authors, historical, included, planned_jobs


def validate_assignment(assignment, assignment_sha256, plan, cards, included, planned_jobs):
    sha(assignment_sha256, 64, "assignment digest")
    require(plan.get("assignment_sha256") == assignment_sha256, "plan is not linked to pinned dispatch assignment")
    envelope(assignment, plan, False)
    assigned = indexed(assignment.get("cards"), "dispatch assignment")
    require(set(assigned) == set(cards), "final plan dropped or added dispatch Oracle IDs")
    for key, item in assigned.items():
        require(set(item) == CARD_FIELDS, "dispatch card has missing or unknown fields")
        for field in CARD_FIELDS:
            require(cards[key].get(field) == item[field], "final plan changed dispatch " + field + " for " + key)
    rows = assignment.get("batches")
    require(isinstance(rows, list) and rows, "missing ownership batches")
    batches, owner, paths, selected = {}, {}, set(), set()
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"batch_id", "worker_id", "oracle_ids", "write_paths"}, "invalid batch")
        key = row["batch_id"]
        require(key != "hub", "reserved batch ID")
        require(isinstance(key, str) and key.strip() and key not in batches, "missing or duplicate batch ID")
        ids = strings(row["oracle_ids"], "batch IDs")
        require(ids <= set(cards) and not ids & set(owner), "foreign or overlapping batch IDs")
        require(all(cards[k]["worker_id"] == row["worker_id"] for k in ids), "batch worker differs from card worker")
        for path in strings(row["write_paths"], "batch write paths", allow_empty=True):
            parsed = PurePosixPath(path)
            require(not parsed.is_absolute() and parsed.as_posix() == path and path != "."
                    and ".." not in parsed.parts and not any(c in path for c in "\\:*?[]")
                    and not any(ord(c) < 32 or ord(c) == 127 for c in path)
                    and not any(p.endswith((".", " ")) for p in parsed.parts), "noncanonical file claim")
            claim = path.casefold()
            require(not any(claim == p or claim.startswith(p + "/") or p.startswith(claim + "/") for p in paths),
                    "overlapping file claims")
            paths.add(claim)
        require(not (ids & included) or ids <= included, "cohort splits an ownership batch")
        if ids <= included:
            selected.add(key)
        batches[key] = ids
        owner.update({k: key for k in ids})
    require(set(owner) == set(cards), "batches do not partition the whole wave")
    require(set(plan["selected_attempts"]) == selected, "selected attempts differ from included batches")
    for key, required in jobs(assignment.get("shared_jobs"), "shared jobs").items():
        require(key in planned_jobs and required <= planned_jobs[key], "cohort omits shared job or selector: " + key)
    return batches, owner


def evidence(plan, observations, root, included, authors, planned_jobs, plan_sha256):
    envelope(observations, plan)
    for key in ("tests", "review", "runtime"):
        require(key in observations, "missing controller " + key + " artifact")
    tests = artifact(root, observations["tests"], True)
    review = artifact(root, observations["review"], True)
    runtime = artifact(root, observations["runtime"], True)
    envelope(tests, plan)
    envelope(review, plan)
    envelope(runtime, plan)
    for value in (observations, tests, review, runtime):
        require(value.get("plan_sha256") == plan_sha256, "observation belongs to another sealed plan")
        require(value.get("cohort_id") == plan["cohort_id"], "observation belongs to another cohort")
    rows = tests.get("jobs")
    require(isinstance(rows, list), "missing observed jobs")
    observed, executions = set(), set()
    for job in rows:
        require(isinstance(job, dict), "invalid observed job")
        key, execution = job.get("job_id"), job.get("execution_id")
        require(isinstance(key, str) and key in planned_jobs and key not in observed, "foreign or duplicate logical job ID")
        require(isinstance(execution, str) and execution.strip() and execution not in executions, "missing or duplicate execution ID")
        observed.add(key)
        executions.add(execution)
        command = job.get("command")
        require(isinstance(command, list) and command and all(isinstance(v, str) and v for v in command), "missing executed command")
        for field in ("observed_before", "observed_after"):
            require(job.get(field) == plan["candidate"], "test source changed or missing " + field)
        require(job.get("finished") is True, "test process did not finish")
        require(type(job.get("exit_code")) is int and job["exit_code"] == 0, "test process did not exit successfully")
        require(strings(job.get("requested_selectors"), "requested selectors") == planned_jobs[key], "requested job selectors differ")
        collected = strings(job.get("collected"), "collected selectors")
        outcomes = job.get("outcomes")
        require(isinstance(outcomes, dict) and set(outcomes) == collected, "collected/outcome selector mismatch")
        require(all(v in {"passed", "failed", "skipped", "xfailed", "xpassed", "error"} for v in outcomes.values()), "unknown test outcome")
        require(not any(v in {"failed", "error"} for v in outcomes.values()), "failed test in candidate report")
        require(all(outcomes.get(s) == "passed" for s in planned_jobs[key]), "required job selector missing, skipped or unsuccessful")
        artifact(root, job.get("log"))
        artifact(root, job.get("raw_report"))
    require(observed == set(planned_jobs), "missing required logical job")
    tested = indexed(tests.get("cards"), "tested cards")
    reviewed = indexed(review.get("cards"), "reviewed cards")
    require(set(tested) == included and set(reviewed) == included, "test/review IDs differ from included IDs")
    reviewer = review.get("reviewer_id")
    require(isinstance(reviewer, str) and reviewer.strip(), "missing reviewer identity")
    require(reviewer not in authors and reviewer != plan["controller_id"], "worker/controller self-review")
    require(runtime.get("agent_id") == reviewer, "reviewer does not match runtime observation")
    invocation = review.get("invocation_id")
    require(isinstance(invocation, str) and invocation.strip(), "missing review invocation identity")
    require(runtime.get("invocation_id") == invocation, "runtime observation belongs to another review invocation")
    require(all(runtime.get(k) == v for k, v in plan["reviewer_route"].items()), "wrong actual reviewer route or effort")
    raw_bytes = artifact(root, runtime.get("raw_observation"))
    if plan["reviewer_route"]["provider"] == "gemini":
        from native_admission import reviewer as verify_native
        raw = decode(raw_bytes)
        require(isinstance(raw, dict) and {"native_plan", "dispatch_ref", "rollout"} <= raw.keys()
                and raw["native_plan"]["sha256"] == plan_sha256, "missing Gemini observation chain")
        observed = verify_native(root, raw["native_plan"], raw["dispatch_ref"], raw["rollout"])
        require(raw == observed and runtime == dict(raw, raw_observation=runtime["raw_observation"]),
                "Gemini observation differs from native evidence")
        message = artifact(root, review.get("note"))
        require(digest(message) == observed["response_sha256"], "review note not bound to native response")
        verdict = decode(message)
        require(isinstance(verdict, dict)
                and all(verdict.get(k) == review[k] for k in ("verdict", "cards", "full_diff_sha256", "plan_sha256"))
                and isinstance(verdict.get("assessment"), str) and verdict["assessment"].strip(),
                "native review does not attest this verdict and scope")
    require(review.get("verdict") == "accept", "independent review did not accept candidate")
    require(review.get("full_diff_sha256") == plan["candidate"]["diff_sha256"], "review does not cover integrated diff")
    artifact(root, review.get("note"))
    return tested, reviewed, planned_jobs


def check_card(card, tested, reviewed, planned_jobs, root):
    key = card["oracle_id"]
    require(key in tested and key in reviewed, "missing per-card test/review evidence")
    test, review = tested[key], reviewed[key]
    require(test.get("source_sha256") == card["source_sha256"], "stale card source identity")
    required = set(card["required_tests"])
    references = strings(test.get("job_ids"), "card job IDs")
    require(references <= set(planned_jobs), "card references an unplanned job")
    require(required <= set().union(*(planned_jobs[k] for k in references)), "card jobs omit required selectors")
    clauses = test.get("clauses")
    expected = set(card["material_clauses"])
    require(isinstance(clauses, dict) and set(clauses) == expected, "missing or foreign material clauses")
    require(strings(review.get("clause_ids"), "review clauses", True) == expected, "review clause coverage differs")
    for claim in clauses.values():
        require(isinstance(claim, dict), "invalid clause record")
        for field in ("owner", "source_ref", "expected_result"):
            require(isinstance(claim.get(field), str) and claim[field].strip(), "missing clause " + field)
        witnesses = strings(claim.get("witnesses"), "clause witnesses")
        require(witnesses <= required, "clause witness outside planned required tests")
    binding = test.get("binding", {})
    require(isinstance(binding, dict), "binding must be an object")
    require(binding.get("kind") == card["binding_kind"], "binding kind differs from plan")
    require(type(binding.get("count")) is int and binding["count"] >= 0, "invalid binding count")
    require(isinstance(binding.get("explanation"), str) and binding["explanation"].strip(), "absent binding explanation")
    require(binding["kind"] != "generated" or binding["count"] > 0, "zero generated bindings")
    gates = test.get("gates")
    require(isinstance(gates, dict) and set(gates) == GATES, "missing production acceptance gate")
    for name, gate in gates.items():
        require(isinstance(gate, dict) and gate.get("outcome") == "passed", "unpassed gate: " + name)
        require(gate.get("job_id") in references, "gate references an unlinked job")
        artifact(root, gate.get("report"))


def reconcile(plan, submissions, observations, root, current_target=None, *, assignment, assignment_sha256, plan_sha256):
    sha(plan_sha256, 64, "plan digest")
    cards, authors, historical, included, planned_jobs = validate_plan(plan)
    batches, owner = validate_assignment(assignment, assignment_sha256, plan, cards, included, planned_jobs)
    require(type(submissions.get("schema")) is int and submissions["schema"] == SCHEMA
            and submissions.get("run_id") == plan["run_id"], "submission envelope differs")
    require(submissions.get("assignment_sha256") == assignment_sha256, "submissions belong to another assignment")
    current_attempts = attempts(submissions.get("current_attempts"), "current attempts")
    require(set(current_attempts) <= set(batches), "current attempt references a foreign batch")
    require(isinstance(submissions.get("cards"), list), "submissions.cards must be a list")
    root = Path(root).resolve()
    errors, rows, by_id = [], [], {}
    for batch, attempt in plan["selected_attempts"].items():
        if current_attempts.get(batch) != attempt:
            errors.append("selected attempt is not current for batch: " + batch)
    for position, item in enumerate(submissions["cards"]):
        try:
            require(isinstance(item, dict), "non-object submission")
            key = oid(item.get("oracle_id"))
        except (GuardError, ValueError, TypeError) as exc:
            errors.append("malformed submission at index " + str(position) + ": " + str(exc))
            continue
        if key not in cards:
            errors.append("foreign submitted Oracle ID: " + key)
        else:
            by_id.setdefault(key, []).append(item)
    proof, proof_error = None, None
    if observations is not None:
        try:
            proof = evidence(plan, observations, root, included, authors, planned_jobs, plan_sha256)
        except (GuardError, OSError, ValueError, TypeError, KeyError) as exc:
            proof_error = str(exc)
            errors.append("evidence rejected: " + proof_error)
    for key, card in cards.items():
        received = by_id.get(key, [])
        state, reason, disposition = "pending", "missing submission", "missing"
        if len(received) > 1:
            state, reason, disposition = "rejected", "duplicate submission", "duplicate"
            errors.append("duplicate submission: " + key)
        elif received:
            item = received[0]
            disposition = item.get("status")
            reason = item.get("reason", "")
            try:
                require(item.get("worker_id") == card["worker_id"], "unexpected worker identity")
                require(isinstance(item.get("attempt_id"), str) and item["attempt_id"].strip()
                        and item["attempt_id"] == current_attempts.get(owner[key]), "submission is not the current batch attempt")
                require(disposition in DISPOSITIONS, "worker cannot assert acceptance or unknown status")
                if disposition in {"blocked", "deferred", "skipped", "failed", "interrupted"}:
                    require(isinstance(reason, str) and reason.strip(), "non-success disposition needs reason")
                if disposition in {"blocked", "deferred", "skipped"}:
                    state = "blocked"
                elif disposition == "failed":
                    state = "rejected"
                elif disposition == "submitted":
                    if key not in included:
                        reason = "submitted; awaiting an included cohort"
                    elif proof_error:
                        state, reason = "rejected", proof_error
                    elif proof is None:
                        reason = "awaiting sealed controller observations"
                    else:
                        check_card(card, *proof, root)
                        state, reason = "accepted", "structural evidence checks passed at candidate"
            except (GuardError, OSError, ValueError, TypeError, KeyError) as exc:
                state, reason = "rejected", str(exc)
                if key not in included:
                    errors.append("invalid excluded submission: " + key + ": " + reason)
        rows.append({"oracle_id": key, "state": state, "disposition": disposition, "reason": reason})
    cohort_accepted = not errors and {r["oracle_id"] for r in rows if r["state"] == "accepted"} == included
    if not cohort_accepted:
        for row in rows:
            if row["state"] == "accepted":
                row.update(state="pending", reason="candidate acceptance withheld; included cohort did not pass in full")
    counts = {state: sum(r["state"] == state for r in rows) for state in ("accepted", "pending", "blocked", "rejected")}
    counts["assigned"] = len(cards)
    require(counts["assigned"] == sum(counts[s] for s in ("accepted", "pending", "blocked", "rejected")), "accounting invariant failed")
    accepted = {r["oracle_id"] for r in rows if r["state"] == "accepted"}
    if current_target is not None:
        candidate(current_target)
    current = accepted if current_target == plan["candidate"] else set()
    complete_at_candidate = cohort_accepted and included == set(cards)
    return {
        "schema": SCHEMA, "run_id": plan["run_id"], "cohort_id": plan["cohort_id"], "plan_sha256": plan_sha256,
        "assignment_sha256": assignment_sha256, "candidate": plan["candidate"],
        "included_ids": sorted(included), "excluded_ids": sorted(set(cards) - included),
        "selected_attempts": plan["selected_attempts"],
        "cohort_complete_at_candidate": cohort_accepted,
        "cohort_complete_current_target": cohort_accepted and current_target == plan["candidate"],
        "claim": "structural reconciliation; production semantics and controller authenticity are external obligations",
        "complete": complete_at_candidate and current_target == plan["candidate"],
        "complete_at_candidate": complete_at_candidate,
        "current_target_matches": None if current_target is None else current_target == plan["candidate"],
        "counts": counts, "rows": rows, "errors": errors,
        "accepted_at_candidate": sorted(accepted), "accepted_current_target": sorted(current),
        "accepted_not_in_recorded_history": sorted(accepted - historical),
        "history_comparison_note": "Diagnostic set difference only; absent historical labels do not prove new implementation or net gain.",
        "historical_accepted_ids": sorted(historical),
        "historical_in_assignment_without_current_proof": sorted((historical & set(cards)) - current),
        "net_current_change": None,
        "net_note": "Historical labels are not a verified baseline; no net gain or regression is inferred.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assignment", required=True, type=Path)
    parser.add_argument("--assignment-sha256", required=True)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--submissions", required=True, type=Path)
    parser.add_argument("--observations", type=Path)
    parser.add_argument("--observations-sha256")
    parser.add_argument("--evidence-root", required=True, type=Path)
    parser.add_argument("--current-target", type=Path, help="controller-observed exact target identity; optional")
    parser.add_argument("--current-target-sha256")
    args = parser.parse_args(argv)
    try:
        require(bool(args.observations) == bool(args.observations_sha256), "observations require independent sealed digest")
        require(bool(args.current_target) == bool(args.current_target_sha256), "current target requires independent sealed digest")
        assignment = pinned(args.assignment, args.assignment_sha256)
        plan = pinned(args.plan, args.plan_sha256)
        observations = pinned(args.observations, args.observations_sha256) if args.observations else None
        submissions = decode(args.submissions.read_bytes())
        target = pinned(args.current_target, args.current_target_sha256) if args.current_target else None
        result = reconcile(plan, submissions, observations, args.evidence_root, target,
                           assignment=assignment, assignment_sha256=args.assignment_sha256, plan_sha256=args.plan_sha256)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["complete"] else 1
    except (GuardError, OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc), "accepted_at_candidate": [], "accepted_current_target": []}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
