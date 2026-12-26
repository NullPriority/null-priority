"""Single-writer hub operations. Each candidate runs in its own Python process."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_guard as guard
import report_adapter as adapter
from hub_jobs import case_token, execution_environment, partition, reservation_key, reserve, terminal, verify_child
from scripts.test_shards import canonical_test_ids


def save(root, value):
    data = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True).encode()
    key = guard.digest(data)
    path = root / key
    try:
        with path.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        guard.require(path.read_bytes() == data, "changed artifact")
    return {"path": key, "sha256": key}


def snapshot(repo, base, inputs, *, measurements=None):
    started = time.monotonic()
    streamed = 0
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo)

    guard.sha(base, 40, "base")
    guard.require(not git("status", "--porcelain", "--untracked-files=all"), "dirty candidate")
    head = git("rev-parse", "HEAD").decode().strip()
    # Read each physical input once per observation. Never retain digests across launches.
    digests = {}
    hashes = {}
    for key, path in inputs.items():
        resolved = Path(path).resolve(strict=True)
        if resolved not in digests:
            with resolved.open("rb") as stream:
                digests[resolved] = hashlib.file_digest(stream, "sha256").hexdigest()
                streamed += resolved.stat().st_size
        hashes[key] = digests[resolved]
    guard.require(hashes, "missing inputs")
    if measurements is not None:
        measurements.update(paths=len(inputs), files=len(digests), bytes_hashed=streamed,
                            elapsed_seconds=time.monotonic() - started)
    return dict(commit=head, tree=git("rev-parse", "HEAD^{tree}").decode().strip(),
                diff_sha256=guard.digest(git("diff", "--binary", base, head)),
                inputs_sha256=guard.digest(json.dumps(hashes, sort_keys=True).encode()),
                profile="commander_review")


class Outcomes(unittest.TextTestResult):
    def startTestRun(self):
        self.passed = []
        self.cases = {}
        self.elapsed = {}

    def startTest(self, test):
        self.started = time.monotonic()
        super().startTest(test)

    def stopTest(self, test):
        self.elapsed[test.id()] = time.monotonic() - self.started
        super().stopTest(test)

    def addSubTest(self, test, subtest, err):
        if not err:
            seen = self.cases.setdefault(test.id(), [])
            if test.id() in self.expected_cases:
                seen.append(case_token(subtest.params))
            else:
                seen.append(None)
        super().addSubTest(test, subtest, err)

    def addSuccess(self, test):
        self.passed.append(test.id())
        super().addSuccess(test)


def produce(root, request):
    # The production runner uses -I. Resolve the candidate's extension before
    # importing any cases, then repeat the binding check at completion.
    sys.path.insert(0, str(Path.cwd()))
    if "runtime" in request and "inputs" in request["runtime"]:
        verify_child(request)
    if "focused" in request.get("runtime", {}):
        from focused_pool import run
        if run(root, request, save):
            if "inputs" in request["runtime"]:
                verify_child(request)
            return
    suite = unittest.defaultTestLoader.loadTestsFromNames(request["required_selectors"])
    ids = list(canonical_test_ids(suite))
    guard.require(ids and ids == sorted(request["required_selectors"]), "wrong collection")
    expected = request.get("required_subcases", {})

    class RunOutcomes(Outcomes):
        expected_cases = expected

    result = unittest.TextTestRunner(resultclass=RunOutcomes).run(suite)
    counts = {k: len(v) for k, v in result.cases.items()}
    with (root / "execution-stats.json").open("x", encoding="utf8") as stream:
        json.dump({"methods_seconds": result.elapsed, "subcase_counts": counts}, stream)
    actual = {name: sorted(result.cases.get(name, ())) for name in expected}
    guard.require(set(expected) <= set(ids) and all(actual[k] and actual[k] == sorted(expected[k])
                                                    for k in expected), "parameter obligations incomplete")
    sidecar = save(root, {"ids": ids, **({"subcases": actual} if expected else {})})
    guard.require(result.wasSuccessful() and not result.skipped and not result.expectedFailures
                  and sorted(result.passed) == ids, "focused tests incomplete")
    if "runtime" in request and "inputs" in request["runtime"]:
        verify_child(request)
    report = dict(schema_version=1, backend="focused-unittest", platform=sys.platform,
                  suite=request["suite"], execution_id=request["execution_id"],
                  candidate=request["candidate"], sidecar=sidecar, passed=ids)
    with (root / "result.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream)


def runner(repo):
    python = repo / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    script = repo / ".agents/skills/null-priority-card-throughput/scripts/hub_evidence.py"
    guard.require(python.is_file() and script.is_file(), "missing candidate environment")
    return [str(python), "-I", "-B", str(script)]


def command(repo, root, spec):
    folder = root / guard.digest(spec["execution_id"].encode())
    return [*runner(repo), "produce", str(folder), "request.json"]


def trace_submissions(repo, base, target, submissions, integrations):
    """Verify immutable Git facts once. A composition requires its existing separate proof."""
    from git_facts import GitFacts

    originals = {s["commit"] for s in submissions}
    guard.require(originals and len(originals) == len(submissions), "missing or duplicate submission")
    facts = GitFacts(repo, base, target, originals, integrations)
    result = {}
    for row in submissions:
        fact = facts.submission(row)
        oid = row["commit"]
        if facts.ancestor(oid, target):
            result[oid] = {"commit": oid, "delta": fact.patch_sha256}
            continue
        matches = [m for m in integrations if m["pinned_input"] == oid and facts.ancestor(m["commit"], target)]
        guard.require(len(matches) == 1, "missing or ambiguous mapped submission")
        link, = matches
        actual = facts.integration(link)
        guard.require(set(actual.paths) == set(fact.paths), "mapped write paths changed")
        if actual.patch_sha256 != fact.patch_sha256:
            guard.require(link.get("form_composition") or link.get("trc_composition"),
                          "unexplained integration delta")
        result[oid] = {"commit": link["commit"], "delta": actual.patch_sha256,
                       "requires_composition_proof": actual.patch_sha256 != fact.patch_sha256}
    return result


def launch(repo, root, dispatch_ref, job_id, observe, *, target=None, reference=None, key=None, controller_id=None):
    """Only a current leased action may start new work. Legacy receipts remain readable."""
    import hub_control

    guard.require(target is not None and reference and key and controller_id, "missing current launch authority")
    guard.require(Path(target.workspace) == repo.resolve() and
                  Path(target.campaign_root) / "artifacts" == root.resolve(), "unbound launch location")
    handle = []

    def start(action, env):
        guard.require(action["dispatch"] == dispatch_ref and action["job_id"] == job_id, "dispatch changed")
        running = _launch_reserved(repo, root, dispatch_ref, job_id, observe, environment=env)
        handle.append(running)
        return {"dispatch": dispatch_ref, "job_id": job_id, "pid": running[0].pid}

    hub_control.apply_action(target, reference, key, "RUN_FOCUSED_TEST",
                             controller_id=controller_id, source=observe()["commit"], operation=start)
    if not handle:
        raise FileExistsError("existing launch receipt")
    return handle[0]


def _launch_reserved(repo, root, dispatch_ref, job_id, observe, *, environment):
    dispatch = guard.artifact(root, dispatch_ref, True)
    spec = dispatch["jobs"][job_id]
    guard.require(spec["job_id"] == job_id, "job identity mismatch")
    if environment is not None:
        environment = execution_environment(spec, environment, runner(repo)[0])
    key = guard.digest(spec["execution_id"].encode())
    folder = root / key
    folder.mkdir()
    before = observe()
    guard.require(before == spec["candidate"], "stale launch")
    (folder / "dispatch.json").write_text(json.dumps(dispatch_ref), encoding="utf8")
    argv = command(repo, root, spec)
    guard.require(spec["command"] == argv, "unsealed command")
    (folder / "request.json").write_text(json.dumps(spec), encoding="utf8")
    # Different execution IDs can request the same work. Reserve before spawning either one.
    reservation = reserve(root, spec, dispatch_ref, managed=environment is not None)
    try:
        started = time.time_ns()
        with (folder / "process.log").open("xb") as log:
            process = subprocess.Popen(argv, cwd=repo, stdout=log, stderr=subprocess.STDOUT, env=environment)
    except OSError:
        # No child started. Preserve the attempted dispatch and log for diagnosis.
        reservation.unlink()
        raise
    return process, folder, before, started


def finish(handle, root, spec, observe):
    process, folder, before, started = handle
    code = process.poll()
    if code != 0:
        terminal(folder, spec, code)
        guard.require(False, "failed execution")
    try:
        receipt = _collect_completion(process, folder, before, started, root, spec, observe)
    except (OSError, TypeError, KeyError, ValueError):
        if not (folder / "receipt.json").exists():
            terminal(folder, spec, code, incomplete=True)
        raise
    terminal(folder, spec, code)
    return receipt


def _collect_completion(process, folder, before, started, root, spec, observe):
    if "inputs" in spec.get("runtime", {}):
        execution_environment(spec, {}, spec["command"][0])
    report = guard.decode((folder / "result.json").read_bytes())
    sidecar = guard.artifact(folder, report["sidecar"])
    save(root, sidecar)
    receipt = adapter.collect_process(
        process, spec, before, observe, started, save(root, (folder / "process.log").read_bytes()),
        save(root, report), guard.decode(sidecar)["ids"])
    guard.require(receipt["observed_after"] == before, "candidate drift")
    with (folder / "receipt.json").open("x", encoding="utf8") as stream:
        json.dump(receipt, stream)
    return receipt


def reconcile(repo, root, plan_ref, assignment_ref, submissions, capture, dispatch_ref, target):
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    guard.require(head == capture["candidate"]["commit"], "wrong normalization checkout")
    for receipt in capture["jobs"]:
        folder = root / guard.digest(receipt["execution_id"].encode())
        guard.require(guard.decode((folder / "receipt.json").read_bytes()) == receipt,
                      "changed completion receipt")
        guard.require(guard.decode((folder / "dispatch.json").read_bytes()) == dispatch_ref,
                      "post-launch dispatch change")
    request = save(root, [plan_ref, save(root, capture), dispatch_ref])
    output = subprocess.check_output([*runner(repo),
                                      "normalize", str(root), request["sha256"]], cwd=repo)
    obs = guard.decode(output)
    return guard.reconcile(guard.artifact(root, plan_ref, True), submissions, obs, root, target,
                           assignment=guard.artifact(root, assignment_ref, True),
                           assignment_sha256=assignment_ref["sha256"], plan_sha256=plan_ref["sha256"])



def record(ledger, identity, phase, **fields):
    """Append under the existing single hub writer lease."""
    required = {"run_id", "wave_id", "cohort_id", "batch_id", "attempt_id", "role"}
    guard.require(required <= identity.keys(), "missing lineage")
    event = dict(identity, **fields, phase=phase, recorded_ns=time.time_ns())
    with ledger.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(event, allow_nan=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def summarize(events, baseline, elapsed_seconds):
    """One wave, ordered events, explicitly verified baseline or None."""
    current = set(baseline or ())
    starts, durations, executions, usage = {}, {}, {}, {}
    selectors = []
    for row in events:
        phase = row["phase"]
        if phase in ("accepted", "invalidated"):
            operation = current.update if phase == "accepted" else current.difference_update
            operation(row["oracle_ids"])
        if phase == "usage":
            key = row["response_id"]
            guard.require(usage.setdefault(key, row["usage"]) == row["usage"], "usage conflict")
        if phase == "verification_end":
            key = row["execution_id"]
            value = (row["selectors"], row["duration_ns"])
            guard.require(executions.setdefault(key, value) == value, "execution conflict")
        if phase == "queued":
            starts[row["attempt_id"]] = row["recorded_ns"]
        if phase == "accepted" and row["attempt_id"] in starts:
            age = row["recorded_ns"] - starts.pop(row["attempt_id"])
            durations.setdefault("queue_to_accept", []).append(age / 1e9)
        if phase in ("review", "repair", "idle", "import", "test"):
            durations.setdefault(phase, []).append(row["duration_ns"] / 1e9)
    for selected, duration in executions.values():
        selectors.extend(selected)
        durations.setdefault("verification", []).append(duration / 1e9)
    net = len(current) - len(set(baseline)) if baseline is not None else None
    totals = {}
    for field in ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"):
        totals[field] = (sum(u[field] for u in usage.values())
                         if usage and all(field in u for u in usage.values()) else None)
    if totals["input_tokens"] is not None and totals["cached_input_tokens"] is not None:
        totals["uncached_input_tokens"] = totals["input_tokens"] - totals["cached_input_tokens"]
    return dict(net=net, per_hour=net * 3600 / elapsed_seconds if net is not None and elapsed_seconds > 0 else None,
                observed_usage=totals, net_per_million=net * 1e6 / totals["total_tokens"]
                if net and net > 0 and totals["total_tokens"] else None,
                repeated_selectors=len(selectors) - len(set(selectors)) if executions else None,
                seconds={k: sum(durations[k]) if k in durations else None
                         for k in ("verification", "review", "repair", "import", "test", "idle")},
                queue_to_accept_seconds=durations.get("queue_to_accept"))


if __name__ == "__main__":
    if sys.argv[1:2] not in (["produce"], ["normalize"]):
        from hub_control import command as controller_command
        raise SystemExit(controller_command(sys.argv[1:]))
    mode, folder, key = sys.argv[1:]
    root = Path(folder)
    if mode == "normalize":
        data = (root / key).read_bytes()
        guard.require(guard.digest(data) == key, "changed request")
        print(json.dumps(adapter.normalize(root, *json.loads(data))))
    else:
        guard.require(mode == "produce", "unknown operation")
        produce(root, guard.decode((root / key).read_bytes()))
