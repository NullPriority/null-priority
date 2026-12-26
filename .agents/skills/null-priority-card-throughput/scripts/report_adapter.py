"""Hub-only conversion of independently sealed process and runtime receipts."""
from pathlib import Path
import json
import subprocess
import sys

import campaign_guard as guard
from campaign_guard import artifact, require
from provider_adapter import qualify_runtime

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from scripts.shard_result_validation import validate_result_document
from scripts.test_shards import test_collection_fingerprint


def check_writes(root, assignment, batch_id, changed, hub_paths):
    """changed comes from Git --no-renames including both sides of moves."""
    root = root.resolve()
    require(all(b["batch_id"] != "hub" for b in assignment["batches"]), "reserved batch ID")
    owners = {}
    require(batch_id in {"hub", *(b["batch_id"] for b in assignment["batches"])},
            "unknown writer")
    for key, paths in [("hub", hub_paths)] + [
        (batch["batch_id"], batch["write_paths"]) for batch in assignment["batches"]
    ]:
        for name in paths:
            require(all(part not in ("", ".", "..") and ":" not in part
                        and part.rstrip(" .") == part for part in name.split("/")), "unsafe path")
            path = root / name
            require(path.resolve().is_relative_to(root) and path.resolve() == path
                    and path.relative_to(root).as_posix() == name, "unsafe claim")
            require(name.casefold() not in owners, "overlapping claims")
            owners[name.casefold()] = key
    for name in changed:
        require(owners.get(name.casefold()) == batch_id, "unclaimed change")


def normalize_job(root, receipt, spec, target):
    require(set(receipt) == {"job_id", "command", "suite", "backend", "platform",
                             "execution_id", "started_ns", "ended_ns", "log", "raw_report",
                             "observed_before", "observed_after", "finished", "exit_code",
                             "collected"}, "unexpected process fields")
    require(receipt["finished"] is True and type(receipt["exit_code"]) is int
            and receipt["exit_code"] == 0, "incomplete or failed process")
    for field in ("observed_before", "observed_after"):
        require(receipt[field] == target, "source drift")
    for field in ("command", "suite", "backend", "platform", "execution_id"):
        require(receipt[field] == spec[field], "wrong execution configuration")
    start, end = receipt["started_ns"], receipt["ended_ns"]
    require(type(start) is type(end) is int and 0 < start <= end, "bad process clock")
    artifact(root, receipt["log"])
    report = artifact(root, receipt["raw_report"], True)
    if spec["backend"] == "focused-unittest":
        ids = receipt["collected"]
        guard.strings(ids, "focused collection")
        require(ids == sorted(spec["required_selectors"]), "selection changed")
        cases = spec.get("required_subcases", {})
        expected_cases = {"subcases": {k: sorted(v) for k, v in cases.items()}} if cases else {}
        require(artifact(root, report["sidecar"], True) == {"ids": ids, **expected_cases}, "sidecar mismatch")
        expected = dict(schema_version=1, backend="focused-unittest", suite=spec["suite"],
                        platform=spec["platform"], execution_id=spec["execution_id"],
                        candidate=target, sidecar=report["sidecar"], passed=ids)
        require(type(report["schema_version"]) is int and report == expected,
                "invalid focused result")
        return dict(receipt, requested_selectors=spec["required_selectors"],
                    outcomes={key: "passed" for key in ids})
    require(type(report["schema_version"]) is int, "bad shard schema")
    validate_result_document(report, expected_suite=spec["suite"],
                             expected_backend=spec["backend"], expected_platform=spec["platform"])
    require(not report["skipped"] and not report["expected_failures"], "incomplete coverage")
    ids = receipt["collected"]
    collected = guard.strings(ids, "collection")
    require(len(ids) == report["tests_run"] and
            test_collection_fingerprint(ids) == report["collection_fingerprint"],
            "collection differs from shard")
    require(set(spec["required_selectors"]) <= collected, "missing selector")
    return {**receipt, "requested_selectors": spec["required_selectors"],
            "outcomes": {selector: "passed" for selector in ids}}


def normalize(root, plan_ref, capture_ref, dispatch_ref):
    """Refs come from the private controller ledger, never from worker output."""
    plan, capture, dispatch = [artifact(root, ref, True)
                               for ref in (plan_ref, capture_ref, dispatch_ref)]
    guard.validate_plan(plan)
    for record in (capture, dispatch):
        guard.envelope(record, plan)
        require(record["plan_sha256"] == plan_ref["sha256"] and
                record["cohort_id"] == plan["cohort_id"], "stale capture")
    specs = dispatch["jobs"]
    require(set(specs) == {j["job_id"] for j in plan["jobs"]}, "dispatch mismatch")
    require(capture["selected_attempts"] == plan["selected_attempts"], "stale attempts")
    receipts = capture["jobs"]
    require(len(receipts) == len(specs) and {r["job_id"] for r in receipts} == set(specs),
            "missing or repeated job")
    require(len({r["execution_id"] for r in receipts}) == len(receipts), "execution reused")
    jobs = []
    for receipt in receipts:
        key = receipt["job_id"]
        spec = specs[key]
        planned = next(j for j in plan["jobs"] if j["job_id"] == key)
        require(spec["required_selectors"] == planned["required_selectors"], "wrong selection")
        jobs.append(normalize_job(root, receipt, spec, plan["candidate"]))
    review = artifact(root, capture["review"], True)
    raw = artifact(root, capture["runtime"], True)
    observed = qualify_runtime(root, plan_ref, dispatch_ref, raw["rollout"])
    require(raw == observed, "runtime source mismatch")
    for record in (raw, review):
        guard.envelope(record, plan)
        require(record["plan_sha256"] == plan_ref["sha256"] and
                record["cohort_id"] == plan["cohort_id"] and
                record["invocation_id"] == dispatch["invocation_id"], "wrong review invocation")
    require(raw["agent_id"] == review["reviewer_id"] == dispatch["agent_id"],
            "wrong reviewer")
    require(all(raw[k] == v for k, v in plan["reviewer_route"].items()), "wrong route")
    require(raw["completed"] is True and review["verdict"] == "accept", "review incomplete")
    base = {k: capture[k] for k in ("schema", "run_id", "controller_id", "candidate",
                                    "cohort_id", "plan_sha256")}
    semantic = artifact(root, capture["semantic_receipts"], True)
    require(all(semantic.get(k) == v for k, v in base.items()), "stale semantics")
    reports = {job["job_id"]: job["raw_report"] for job in jobs}
    require(dispatch["semantic_sha256"] == capture["semantic_receipts"]["sha256"],
            "unsealed semantic mapping")
    for card in semantic["cards"]:
        for gate in card["gates"].values():
            require(set(gate) == {"job_id", "selector"}, "unexpected gate fields")
            gate["report"] = reports[gate["job_id"]]
            selector = gate.pop("selector")
            require(selector in specs[gate["job_id"]]["required_selectors"],
                    "gate selector outside sealed job")
            gate["outcome"] = "passed"
    tests = dict(base, jobs=jobs, cards=semantic["cards"])
    runtime = dict(raw, raw_observation=capture["runtime"])

    def persist(value):
        data = json.dumps(value, sort_keys=True, allow_nan=False).encode()
        digest = guard.digest(data)
        path = root / (digest + ".json")
        try:
            with path.open("xb") as stream:
                stream.write(data)
        except FileExistsError:
            require(path.read_bytes() == data, "artifact collision")
        return {"path": path.name, "sha256": digest}

    return dict(base, tests=persist(tests), review=capture["review"], runtime=persist(runtime))

def check_commit(root, assignment, batch_id, commit, base, hub_paths):
    """Check committed changes against the writer's exact claims before integration."""
    for oid in (commit, base):
        guard.sha(oid, 40, "commit")
    names = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, commit, "--"], cwd=root
    ).decode().split("\0")
    check_writes(root, assignment, batch_id, names[:-1], hub_paths)


def collect_process(process, spec, before, snapshot, started_ns, log_ref, report_ref, collected):
    """Called by the existing hub after draining streams and closing report files."""
    from time import time_ns

    code = process.poll()
    require(type(code) is int, "process still running")
    require(isinstance(process.args, (list, tuple)), "need actual argv")
    return {
        **{key: spec[key] for key in ("job_id", "execution_id", "suite", "platform", "backend")},
        "command": list(process.args), "finished": True, "exit_code": code,
        "started_ns": started_ns, "ended_ns": time_ns(), "observed_before": before,
        "observed_after": snapshot(), "log": log_ref, "raw_report": report_ref,
        "collected": collected,
    }


def observe_codex(stream, dispatch):
    """Read the authorized reviewer's own Desktop rollout for one pinned turn."""
    turn = dispatch["invocation_id"]
    agent = dispatch["agent_id"]
    contexts, models, completed = set(), set(), 0
    for line in stream:
        row = guard.decode(line)
        data = row["payload"]
        if row["type"] == "session_meta":
            require(data["id"] == agent, "foreign session")
        if data.get("turn_id") != turn:
            continue
        require(not completed, "records after completion")
        if row["type"] == "turn_context":
            contexts.add((data["model"], data["effort"]))
        elif row["type"] == "token_usage_record":
            require(data["thread_id"] == agent, "foreign thread")
            models.add(data["model"])
        elif data.get("type") == "task_complete":
            completed += 1
    require(len(contexts) == completed == 1, "missing or ambiguous turn")
    model, effort = contexts.pop()
    require(models == {model}, "unconfirmed effective model")
    return {**{k: dispatch[k] for k in ("schema", "run_id", "controller_id", "cohort_id",
                                       "plan_sha256", "candidate", "agent_id", "invocation_id")},
            "provider": "openai", "model_id": model, "effort": effort, "completed": True}
