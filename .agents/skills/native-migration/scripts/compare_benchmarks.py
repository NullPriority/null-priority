"""Compare exact native workloads, trusted replay endpoints, and matched profiles."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median
import subprocess
import tempfile


TERMINAL = frozenset({"win", "draw"})
OUTCOME_FIELDS = ("outcome", "turn", "revision", "submitted", "accepted", "events")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write("\n")


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


@dataclass(frozen=True)
class Run:
    label: str
    metadata: dict
    rows: tuple[tuple[str, dict], ...]

    def identity(self):
        keys = ("catalog_fingerprint", "policy", "workers", "max_decisions", "max_ms")
        return {
            **{key: self.metadata.get(key) for key in keys},
            "setup": self.metadata.get("setup"),
            "schedule": [
                [stage, row["index"], row["seed"], row.get("policy_seed")]
                for stage, row in self.rows
            ],
        }


def runs(data):
    if "receipts" in data:
        result = []
        for case in data["receipts"]:
            observed = []
            for row in case["attempts"]:
                if row["observed"] is None:
                    raise ValueError(f"{case['id']} has an unreported {row['stage']} attempt")
                observed.append((row["stage"], row["observed"]))
            result.append(Run(case["id"], case["runner_metadata"], tuple(observed)))
        return result
    return [Run("direct", data, tuple(("measured", row) for row in data["attempts"]))]


def outcome(row):
    return {key: row.get(key) for key in OUTCOME_FIELDS}


def quantiles(values):
    if not values:
        return {"count": 0, "p50": None, "p95": None}
    values = sorted(values)
    return {"count": len(values), "p50": median(values), "p95": values[ceil(.95 * len(values)) - 1]}


def rates(raw, cases):
    scope = defaultdict(list)
    for case in cases:
        for stage, row in case.rows:
            scope[case.metadata.get("setup", {}).get("format")].append((stage, row))
    process_cpu = [case.metadata.get("process_cpu_ms") for case in cases]
    cpu_seconds = sum(process_cpu) / 1000 if all(value is not None for value in process_cpu) else None
    wall = raw.get("suite_outer_wall_s")
    includes_process_start = wall is not None
    if wall is None:
        wall = sum(case.metadata["elapsed_ms"] for case in cases) / 1000
    count = 0
    summaries = {}
    for format_name, rows in scope.items():
        completed = [row for stage, row in rows if stage == "measured" and row["outcome"]["status"] in TERMINAL]
        count += len(completed)
        summaries[format_name] = {
            "measured": sum(stage == "measured" for stage, _ in rows),
            "warmups": sum(stage == "warmup" for stage, _ in rows),
            "completed": len(completed),
            "total_ms": quantiles([row["total_ms"] for row in completed]),
            "execute_ms": quantiles([row["execute_ms"] for row in completed]),
        }
    return {
        "format": summaries,
        "wall_seconds": wall,
        "wall_includes_process_start": includes_process_start,
        "cpu_seconds": cpu_seconds,
        "completed_per_wall_second": count / wall if wall else None,
        "completed_per_cpu_second": count / cpu_seconds if cpu_seconds else None,
    }


def compare_receipts(name, before_path, after_path):
    before_raw, after_raw = load(before_path), load(after_path)
    before, after = runs(before_raw), runs(after_raw)
    errors = []
    checked = 0
    if [case.label for case in before] != [case.label for case in after]:
        errors.append({"reason": "case schedule changed"})
    else:
        for old, new in zip(before, after, strict=True):
            if old.identity() != new.identity():
                errors.append({"case": old.label, "reason": "artifact, setup, policy or seed changed"})
                continue
            for (stage, first), (_, second) in zip(old.rows, new.rows, strict=True):
                checked += 1
                if outcome(first) != outcome(second):
                    errors.append({
                        "case": old.label, "stage": stage, "seed": first["seed"],
                        "before": outcome(first), "after": outcome(second),
                    })
    return {
        "name": name, "equivalent_aggregates": not errors, "attempt_pairs": checked,
        "mismatches": errors,
        "before_receipt_sha256": digest(before_path), "after_receipt_sha256": digest(after_path),
        "before": rates(before_raw, before), "after": rates(after_raw, after),
    }


def scope_totals(path):
    data = load(path)
    totals = defaultdict(lambda: {"calls": 0, "self_ns": 0, "inclusive_ns": 0})
    for row in data["timing"]["paths"]:
        total = totals[row["scopes"][-1]]
        for field in total:
            total[field] += row[field]
    return data, totals


def compare_profiles(name, before_path, after_path, before_run_path, after_run_path):
    first, before = scope_totals(before_path)
    second, after = scope_totals(after_path)
    compared = compare_receipts(name, before_run_path, after_run_path)
    if (
        not compared["equivalent_aggregates"]
        or any(first[field] != second[field] for field in ("catalog_fingerprint", "policy", "workers", "attempts"))
        or any(data["timing"]["omitted_spans"] for data in (first, second))
    ):
        return {"name": name, "equivalent_workload": False, "comparison": compared}
    accepted = sum(row["accepted"] for case in runs(load(before_run_path)) for _, row in case.rows)
    scopes = []
    for label in sorted(before.keys() & after.keys()):
        old, new = before[label], after[label]
        scopes.append({
            "scope": label, "before": old, "after": new,
            "before_calls_per_command": old["calls"] / accepted if accepted else None,
            "after_calls_per_command": new["calls"] / accepted if accepted else None,
            "before_self_ns_per_command": old["self_ns"] / accepted if accepted else None,
            "after_self_ns_per_command": new["self_ns"] / accepted if accepted else None,
            "before_inclusive_ns_per_command": old["inclusive_ns"] / accepted if accepted else None,
            "after_inclusive_ns_per_command": new["inclusive_ns"] / accepted if accepted else None,
            "after_to_before_self_ratio": new["self_ns"] / old["self_ns"] if old["self_ns"] else None,
        })

    def top(values, field):
        return [
            {"scope": label, **values[label]}
            for label in sorted(values, key=lambda label: (-values[label][field], label))[:20]
        ]

    return {
        "name": name, "equivalent_workload": True, "accepted": accepted,
        "before_profile_sha256": digest(before_path), "after_profile_sha256": digest(after_path),
        "before_top20_self": top(before, "self_ns"), "after_top20_self": top(after, "self_ns"),
        "before_top20_inclusive": top(before, "inclusive_ns"),
        "after_top20_inclusive": top(after, "inclusive_ns"),
        "matched_scope_coefficients": scopes,
        "before_only_scopes": sorted(before.keys() - after.keys()),
        "after_only_scopes": sorted(after.keys() - before.keys()),
    }


def invoke(executable, arguments, timeout):
    result = subprocess.run(
        [str(executable), *map(str, arguments)], capture_output=True, check=False, timeout=timeout,
    )
    try:
        receipt = json.loads(result.stdout)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"native executable returned {result.returncode} without a structured receipt") from error
    return result.returncode, receipt


def checkpoint(executable, artifact, source, commands, destination, accepted, timeout):
    code, receipt = invoke(
        executable, ["checkpoint", "--artifact", artifact, "--resume", source,
                     "--commands", commands, "--output", destination], timeout,
    )
    if code != 0 or receipt.get("status") != "saved" or receipt.get("accepted") != accepted:
        raise ValueError(f"expected {accepted} accepted replay commands, got exit {code}: {receipt}")
    snapshot = destination.read_bytes()
    if json.loads(snapshot)["state"]["revision"] != receipt["revision"]:
        raise ValueError("checkpoint revision differs from its native command receipt")
    return snapshot, receipt


def stale_check(executable, artifact, source, commands, destination, timeout):
    code, receipt = invoke(
        executable, ["checkpoint", "--artifact", artifact, "--resume", source,
                     "--commands", commands, "--output", destination], timeout,
    )
    if (
        code != 3 or receipt.get("accepted") != 0 or destination.exists()
        or receipt.get("error", {}).get("code") != "stale_revision"
    ):
        raise ValueError(f"stale replay did not reject without a new checkpoint: {receipt}")
    return receipt


def verify_prefix(label, artifact, initial, command_path, before, after, work, evidence, timeout):
    commands = load(command_path)
    if not commands:
        raise ValueError("fixed prefix must contain at least one command")
    hashes = []
    previous = [initial, initial]
    endpoints = []
    for index, command in enumerate(commands, start=1):
        one = work / f"step-{index}.commands.json"
        save(one, [command])
        payloads = []
        receipts = []
        current = []
        for slot, executable in enumerate((before, after)):
            output = work / f"step-{index}-{slot}.snapshot.json"
            raw, receipt = checkpoint(executable, artifact, previous[slot], one, output, 1, timeout)
            current.append(output)
            payloads.append(raw)
            receipts.append(receipt)
        if payloads[0] != payloads[1]:
            for slot, raw in enumerate(payloads):
                (evidence / f"{label}-divergent-step-{index}-{slot}.json").write_bytes(raw)
            raise ValueError(f"snapshot bytes differ after restored command {index}")
        if receipts[0] != receipts[1] or receipts[0]["revision"] != command["expected_revision"] + 1:
            raise ValueError(f"accepted-command receipt differs after restored command {index}")
        hashes.append({
            "step": index, "input_sha256": digest(one), "snapshot_sha256": sha256(payloads[0]).hexdigest(),
            "receipt": receipts[0],
        })
        previous = current
        endpoints = payloads
    terminal_digests = []
    stale_receipts = []
    for slot, executable in enumerate((before, after)):
        direct = work / f"uninterrupted-{slot}.snapshot.json"
        raw, receipt = checkpoint(executable, artifact, initial, command_path, direct, len(commands), timeout)
        if raw != endpoints[slot] or receipt["revision"] != hashes[-1]["receipt"]["revision"]:
            raise ValueError("uninterrupted replay and restore-per-command endpoint differ")
        endpoint = evidence / f"{label}-uninterrupted-{slot}.json"
        endpoint.write_bytes(raw)
        terminal_digests.append({"path": endpoint.name, "sha256": sha256(raw).hexdigest(), "receipt": receipt})
        stale_receipts.append(stale_check(
            executable, artifact, direct, work / "step-1.commands.json",
            work / f"unexpected-stale-{slot}.snapshot.json", timeout,
        ))
    return {
        "fixture": label, "equal": True, "artifact": str(artifact), "artifact_sha256": digest(artifact),
        "initial": str(initial), "initial_sha256": digest(initial),
        "commands": str(command_path), "commands_sha256": digest(command_path),
        "trace_count": len(commands), "after_each_restore": hashes,
        "uninterrupted_endpoints": terminal_digests, "stale_rejections": stale_receipts,
    }


def verify_flight(name, artifact, case, row, after, before, work, timeout):
    if row["outcome"]["status"] not in TERMINAL:
        raise ValueError("the referenced old flight never completed")
    setup, metadata = case.metadata["setup"], case.metadata
    proof_path = work / "candidate-flight.json"
    arguments = [
        "proof", "--artifact", artifact, "--format", setup["format"],
        "--seed", setup["seed"], "--attempt-index", row["index"],
        "--first", setup["first"], "--life", setup["starting_life"],
        "--policy", metadata["policy"], "--max-decisions", metadata["max_decisions"],
        "--max-ms", int(metadata["max_ms"]), "--output", proof_path,
    ]
    if row.get("policy_seed") is not None:
        arguments.extend(("--policy-seed", row["policy_seed"]))
    for deck in setup["decks"]:
        arguments.extend(("--deck", deck))
    code, receipt = invoke(after, arguments, timeout)
    if code != 0 or receipt.get("status") != "proof_saved":
        raise ValueError(f"native proof flight failed: {receipt}")
    proof = load(proof_path)
    required = ("outcome", "events", "accepted", "revision", "turn", "policy_seed")
    if any(proof.get(key) != row.get(key) for key in required):
        raise ValueError("proof flight differs from the old independent self-play aggregate")
    if proof.get("catalog_fingerprint") != metadata["catalog_fingerprint"]:
        raise ValueError("proof flight used another catalog")
    original_state = work / "candidate-start.json"
    original_state.write_bytes(proof["initial_snapshot_json"].encode("utf-8"))
    command_path = work / "candidate-commands.json"
    save(command_path, proof["commands"])
    if len(proof["commands"]) != row["accepted"]:
        raise ValueError("proof flight did not capture every accepted command")
    old_output = work / "m2-replay-final.json"
    terminal, replay_receipt = checkpoint(
        before, artifact, original_state, command_path, old_output, row["accepted"], timeout,
    )
    expected = proof["final_snapshot_json"].encode("utf-8")
    same = terminal == expected and replay_receipt["revision"] == proof["revision"]
    return {
        "workload": name, "case": case.label, "seed": row["seed"], "decks": setup["decks"],
        "equal_replay_endpoint": same, "old_independent_aggregate_matches": True,
        "initial_sha256": digest(original_state), "command_sha256": digest(command_path),
        "candidate_final_sha256": sha256(expected).hexdigest(),
        "old_fixed_replay_final_sha256": sha256(terminal).hexdigest(),
        "command_count": row["accepted"], "outcome": row["outcome"], "revision": row["revision"],
        "turn": row["turn"], "events": row["events"],
    }


def retain_flight_files(work, evidence, prefix):
    retained = []
    for name in ("candidate-flight.json", "candidate-start.json", "candidate-commands.json", "m2-replay-final.json"):
        partial = work / name
        if partial.is_file():
            filename = f"{prefix}-{name}"
            (evidence / filename).write_bytes(partial.read_bytes())
            retained.append(filename)
    return retained


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--before-bin", type=Path)
    parser.add_argument("--after-bin", type=Path)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--compare", action="append", nargs=3, metavar=("NAME", "BEFORE", "AFTER"))
    parser.add_argument("--profile", action="append", nargs=5, metavar=(
        "NAME", "BEFORE_SCOPES", "AFTER_SCOPES", "BEFORE_RUN", "AFTER_RUN",
    ))
    parser.add_argument("--prefix", action="append", nargs=4, metavar=("NAME", "ARTIFACT", "START", "COMMANDS"))
    parser.add_argument("--flight", action="append", nargs=3, metavar=("NAME", "ARTIFACT", "OLD_SUMMARY"))
    parser.add_argument("--retain-flight", action="append", nargs=2, default=[], metavar=("NAME", "CASE"))
    args = parser.parse_args()
    if not (args.compare or args.profile or args.prefix or args.flight) or args.timeout <= 0:
        parser.error("select workloads and a positive timeout")
    if (args.prefix or args.flight) and not (args.before_bin and args.after_bin):
        parser.error("both exact binaries are required for replay or flight checks")
    retain = {tuple(pair) for pair in args.retain_flight}
    cases = {(name, case.label) for name, _, summary in (args.flight or []) for case in runs(load(summary))}
    if retain - cases:
        parser.error("each retained flight must name a case in a selected workload")
    for label, *_ in (args.prefix or []) + (args.flight or []):
        if not label or not all(char.isascii() and (char.isalnum() or char in "-_") for char in label):
            parser.error("proof labels must be simple file names")
    evidence = args.output_dir.resolve()
    evidence.mkdir(parents=True)
    before = args.before_bin.resolve() if args.before_bin else None
    after = args.after_bin.resolve() if args.after_bin else None
    report = {
        "version": 1,
        "before_binary_sha256": digest(before) if before else None,
        "after_binary_sha256": digest(after) if after else None,
        "comparisons": [compare_receipts(*entry) for entry in (args.compare or [])],
        "profiles": [compare_profiles(*entry) for entry in (args.profile or [])],
        "prefixes": [],
        "flights": [],
    }
    for label, artifact, initial, commands in args.prefix or []:
        with tempfile.TemporaryDirectory(dir=evidence, prefix="prefix-") as temporary:
            try:
                report["prefixes"].append(verify_prefix(
                    label, Path(artifact).resolve(), Path(initial).resolve(), Path(commands).resolve(),
                    before, after, Path(temporary), evidence, args.timeout,
                ))
            except (ValueError, subprocess.TimeoutExpired) as error:
                report["prefixes"].append({"fixture": label, "equal": False, "detail": str(error)})
    for name, artifact, old_summary in args.flight or []:
        for index, case in enumerate(runs(load(old_summary))):
            with tempfile.TemporaryDirectory(dir=evidence, prefix="flight-") as temporary:
                work = Path(temporary)
                try:
                    first_measured = next(row for stage, row in case.rows if stage == "measured")
                    checked = verify_flight(
                        name, Path(artifact).resolve(), case, first_measured, after, before,
                        work, args.timeout,
                    )
                    if not checked["equal_replay_endpoint"] or (name, case.label) in retain:
                        checked["retained"] = retain_flight_files(work, evidence, f"{name}-{index}")
                except (ValueError, StopIteration, subprocess.TimeoutExpired) as error:
                    checked = {
                        "workload": name, "case": case.label, "equal_replay_endpoint": False,
                        "detail": str(error), "retained": retain_flight_files(work, evidence, f"{name}-{index}"),
                    }
                report["flights"].append(checked)
    report["matched"] = (
        all(row["equivalent_aggregates"] for row in report["comparisons"])
        and all(row["equivalent_workload"] for row in report["profiles"])
        and all(row["equal"] for row in report["prefixes"])
        and all(row["equal_replay_endpoint"] for row in report["flights"])
    )
    save(evidence / "comparison.json", report)
    return 0 if report["matched"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
