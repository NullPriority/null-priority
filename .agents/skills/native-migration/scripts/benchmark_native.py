"""Run an exact declared native benchmark roster on a standalone binary."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from math import ceil
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter

from measure_native import inputs, invoke


COMPLETED = frozenset({"win", "draw"})
ASSETS = Path(__file__).resolve().parents[1] / "assets"
DEFAULT_ROSTER = ASSETS / "development-decks.json"
INTERACTION_ROSTER = ASSETS / "interaction-decks.json"


@dataclass(frozen=True)
class Case:
    id: str
    format: str
    decks: tuple[str, ...]
    measured_seed: int
    warmups: int
    samples: int


def rotation(group, offset):
    return group[offset:] + group[:offset]


def schedule(names, seed, warmups, samples, suite):
    if suite == "admission":
        return [
            Case(f"admission-{block + 1}", "pod", names[block::2], seed + 3001 + 16 * block, 0, 1)
            for block in range(2)
        ]
    if suite == "policy-smoke":
        return [
            Case("smoke-duel", "duel", (names[0], names[3]), seed + 2001, 0, 1),
            Case("smoke-pod", "pod", (names[1], names[4], names[2], names[5]), seed + 2017, 0, 1),
        ]
    result = []
    for block in range(len(names) // 2):
        pair = names[2 * block:2 * block + 2]
        for seat_rotation in range(2):
            result.append(Case(
                f"duel-{block + 1}-{seat_rotation + 1}", "duel",
                rotation(pair, seat_rotation), seed + 1 + 16 * block, warmups, samples,
            ))
    pods = [names] if suite == "interaction" else [names[::2], names[1::2]]
    for block, pod in enumerate(pods):
        for seat_rotation in range(4):
            case_id = f"pod-{seat_rotation + 1}" if suite == "interaction" else f"pod-{block + 1}-{seat_rotation + 1}"
            result.append(Case(
                case_id, "pod",
                rotation(pod, seat_rotation), seed + 1001 + 16 * block, warmups, samples,
            ))
    return result


def roster_and_artifact(roster_path, artifact_path, expected_fingerprint, *, deck_count=8):
    roster = json.loads(roster_path.read_text(encoding="utf-8"))["decks"]
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    if artifact.get("fingerprint") != expected_fingerprint:
        raise ValueError("artifact fingerprint does not match the explicit development pack")
    names = tuple(deck["name"] for deck in roster)
    parts = {deck["name"]: deck for deck in artifact["decks"]}
    if len(names) != deck_count or len(parts) != deck_count or set(names) != set(parts):
        raise ValueError(f"artifact must contain all {deck_count} exact benchmark rosters")
    definitions = {card["id"]: card for card in artifact["cards"]}
    manifest = []
    for deck in roster:
        actual = parts[deck["name"]]
        commander = definitions[actual["commander"]]["name"]
        main = Counter()
        land_count = 0
        for entry in actual["main"]:
            card = definitions[entry["card"]]
            main[card["name"]] += entry["quantity"]
            if "land" in card["card_types"]:
                land_count += entry["quantity"]
        expected = Counter()
        for entry in deck["main"]:
            expected[entry["card"]] += entry["quantity"]
        if commander != deck["commander"] or main != expected or sum(main.values()) != 99:
            raise ValueError(f"inexact physical roster for {deck['name']}")
        manifest.append({
            "name": deck["name"],
            "commander": commander,
            "cards": 100,
            "lands": land_count,
        })
    return names, manifest


def run_case(args, case):
    count = case.warmups + case.samples
    start_seed = case.measured_seed - case.warmups
    command = [
        str(args.binary), "play", "--artifact", str(args.artifact), "--format", case.format,
        "--life", "40", "--first", "0", "--policy", args.policy, "--jobs", "1",
        "--games", str(count), "--seed", str(start_seed),
        "--max-decisions", str(args.max_decisions), "--max-ms", str(args.max_ms),
    ]
    for name in case.decks:
        command.extend(("--deck", name))
    receipt, code = invoke(command, args.timeout)
    report = receipt.get("report") or {}
    indexed = {}
    invalid = False
    allowed_modes = ("win", "draw", "unsupported", "admission_rejected", "rejected",
                     "engine_error", "policy_stop", "decision_cap", "timeout", "stalled")
    if "attempts" in report:
        setup = report.get("setup") or {}
        invalid = (
            report.get("version") != 2
            or report.get("profile") != "optimized"
            or report.get("policy") != args.policy
            or report.get("workers") != 1
            or report.get("instrumented") is not False
            or report.get("timing_feature_compiled") is not False
            or report.get("catalog_fingerprint") != args.expect_fingerprint
            or setup.get("decks") != list(case.decks)
            or setup.get("seed") != start_seed
            or setup.get("first") != 0
            or setup.get("starting_life") != 40
            or setup.get("format") != case.format
            or report.get("max_decisions") != args.max_decisions
            or report.get("max_ms") != args.max_ms
        )
        for row in report["attempts"]:
            index = row.get("index")
            if (type(index) is not int or not 0 <= index < count or index in indexed
                or row.get("seed") != start_seed + index
                or (row.get("outcome") or {}).get("status") not in allowed_modes
            ):
                invalid = True
                continue
            indexed[index] = row
        completed = sum(row["outcome"]["status"] in COMPLETED for row in indexed.values())
        if report.get("completed") != completed or (code == 0) != (completed == count):
            invalid = True
    attempts = []
    for index in range(count):
        observed = indexed.get(index)
        if invalid:
            status = "invalid_runner_receipt"
        elif observed is not None:
            status = observed["outcome"]["status"]
        elif receipt["status"] == "outer_timeout":
            status = "unreported_outer_timeout"
        else:
            status = report.get("status", receipt["status"])
            if status == "runner_receipt":
                status = "missing_attempt"
        attempts.append({
            "index": index,
            "stage": "warmup" if index < case.warmups else "measured",
            "seed": start_seed + index,
            "started": True if observed is not None else None,
            "status": status,
            "observed": observed,
        })
    overhead = None
    if all(isinstance(report.get(field), (float, int)) for field in (
        "elapsed_ms", "artifact_load_ms", "input_setup_ms"
    )):
        overhead = max(0, receipt["wall_s"] * 1_000 - report["elapsed_ms"]
                       - report["artifact_load_ms"] - report["input_setup_ms"])
    return {
        **asdict(case),
        "exit_code": code,
        "external_wall_s": receipt["wall_s"],
        "process_start_and_reporting_ms": overhead,
        "receipt_status": "invalid_runner_receipt" if invalid else receipt["status"],
        "runner_metadata": {key: value for key, value in report.items() if key != "attempts"},
        "diagnostic": {key: value for key, value in receipt.items() if key != "report"},
        "attempts": attempts,
    }


def quantiles(values):
    if not values:
        return {"samples": 0, "p50": None, "p95": None}
    values = sorted(values)
    return {"samples": len(values), "p50": median(values), "p95": values[ceil(len(values) * .95) - 1]}


def describe(rows):
    completed = [row["observed"] for row in rows if row["status"] in COMPLETED]
    cohort = {
        "planned": len(rows),
        "reported_started": sum(row["started"] is True for row in rows),
        "completion_count": len(completed),
        "outcomes": dict(sorted(Counter(row["status"] for row in rows).items())),
    }
    for key in ("setup_ms", "execute_ms", "total_ms", "turn", "accepted", "events", "process_cpu_ms"):
        cohort[key] = quantiles([row[key] for row in completed if row.get(key) is not None])
    return cohort


def describe_format(receipts, name):
    cases = [case for case in receipts if case["format"] == name]
    warmup = [row for case in cases for row in case["attempts"] if row["stage"] == "warmup"]
    measured = [row for case in cases for row in case["attempts"] if row["stage"] == "measured"]
    first = [case["attempts"][case["warmups"]] for case in cases]
    external = sum(case["external_wall_s"] for case in cases)
    processes_cpu = [case["runner_metadata"].get("process_cpu_ms") for case in cases]
    cpu_seconds = sum(processes_cpu) / 1_000 if all(value is not None for value in processes_cpu) else None
    summary = describe(measured)
    summary["first_measured_by_rotation"] = describe(first)
    summary["warmup"] = describe(warmup)
    summary["external_wall_s_including_warmup"] = external
    summary["process_cpu_s_including_warmup"] = cpu_seconds
    summary["completed_measured_per_outer_wall_second"] = summary["completion_count"] / external if external else None
    summary["completed_measured_per_reported_cpu_second"] = summary["completion_count"] / cpu_seconds if cpu_seconds else None
    for field in ("artifact_load_ms", "input_setup_ms"):
        summary[field] = quantiles([case["runner_metadata"][field] for case in cases
                                    if field in case["runner_metadata"]])
    summary["process_start_and_reporting_ms"] = quantiles(
        [case["process_start_and_reporting_ms"] for case in cases
         if case["process_start_and_reporting_ms"] is not None]
    )
    slow = [(row["observed"]["total_ms"], case["id"], row["seed"], case["decks"])
            for case in cases for row in case["attempts"]
            if row["stage"] == "measured" and row["status"] in COMPLETED]
    if slow:
        milliseconds, label, seed, decks = max(slow)
        summary["slowest_completed"] = {
            "case": label, "seed": seed, "decks": decks, "total_ms": milliseconds,
        }
    return summary


def show_progress(case):
    counts = Counter(row["status"] for row in case["attempts"])
    statuses = ", ".join(f"{status}={count}" for status, count in sorted(counts.items()))
    print(f"{case['id']}: {statuses}", file=sys.stderr, flush=True)
    for row in case["attempts"]:
        outcome = (row["observed"] or {}).get("outcome", {})
        error = outcome.get("error") or {}
        if error:
            print(
                f"  seed {row['seed']} {row['stage']} {error.get('code', row['status'])}, "
                f"turn {row['observed'].get('turn')}, accepted {row['observed'].get('accepted')}",
                file=sys.stderr,
                flush=True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--expect-fingerprint", required=True)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--suite", choices=("controlled", "policy-smoke", "admission", "interaction"), default="controlled")
    parser.add_argument("--policy")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--max-decisions", type=int, default=12_000)
    parser.add_argument("--max-ms", type=int, default=30_000)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--samples", type=int, default=2)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    interaction = args.suite == "interaction"
    if args.roster is None:
        args.roster = INTERACTION_ROSTER if interaction else DEFAULT_ROSTER
    if args.policy is None:
        args.policy = "bounded-context-v4" if interaction else "bounded-tactics-v2"
    if args.seed is None:
        args.seed = 6_622_000 if interaction else 6_240_000
    if (args.seed < args.warmups or args.seed + args.samples + 3017 >= 2**64
        or min(args.max_decisions, args.max_ms, args.timeout, args.samples) <= 0
        or args.warmups < 0 or args.output.exists()):
        parser.error("invalid seed/count/cap, or output already exists")
    if not args.plan_only and args.binary is None:
        parser.error("--binary is required unless using --plan-only")
    if args.suite == "admission":
        args.max_decisions = 1
    args.artifact = args.artifact.resolve()
    if args.binary is not None:
        args.binary = args.binary.resolve()
    names, manifest = roster_and_artifact(
        args.roster, args.artifact, args.expect_fingerprint, deck_count=4 if interaction else 8,
    )
    cases = schedule(names, args.seed, args.warmups, args.samples, args.suite)
    report = {
        "version": 1,
        "suite": args.suite,
        "binary": inputs(args.binary) if args.binary else None,
        "artifact": inputs(args.artifact),
        "artifact_fingerprint": args.expect_fingerprint,
        "roster_input": inputs(args.roster),
        "reference": inputs(args.reference) if args.reference else None,
        "roster": manifest,
        "policy": args.policy,
        "max_decisions": args.max_decisions,
        "max_ms": args.max_ms,
        "outer_timeout_s": args.timeout,
        "host": platform.platform(),
        "case_plan": [asdict(case) for case in cases],
    }
    if not args.plan_only:
        report["started_at_utc"] = datetime.now(timezone.utc).isoformat()
        start = perf_counter()
        receipts = []
        for case in cases:
            receipt = run_case(args, case)
            receipts.append(receipt)
            show_progress(receipt)
        report["suite_outer_wall_s"] = perf_counter() - start
        report["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
        report["format"] = {name: describe_format(receipts, name) for name in ("duel", "pod")}
        report["receipts"] = receipts
        measured_completions = sum(
            row["stage"] == "measured" and row["status"] in COMPLETED
            for case in receipts for row in case["attempts"]
        )
        report["suite_completed_measured_per_outer_wall_second"] = (
            measured_completions / report["suite_outer_wall_s"]
        )
        complete = all(
            row["status"] in COMPLETED
            for case in receipts for row in case["attempts"]
        )
        if args.suite == "admission":
            complete = all(
                case["exit_code"] == 3
                and case["attempts"][0]["status"] == "decision_cap"
                and case["attempts"][0]["observed"]["accepted"] == 1
                for case in receipts
            )
            report["all_rosters_admitted"] = complete
    else:
        complete = True
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    return 0 if complete else 3


if __name__ == "__main__":
    raise SystemExit(main())
