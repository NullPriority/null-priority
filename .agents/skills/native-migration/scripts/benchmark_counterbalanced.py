"""Run two clean native benchmark blocks in AB then BA order."""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest
import json
from math import ceil
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter


TERMINAL = {"win", "draw"}
INTERACTION_ROSTER_SHA256 = "d79947e2dff32881865636de0e61c9d252410405999100866042020300f73913"
STARTS = {"development": 48, "legacy-duel": 12, "legacy-pod": 12, "interaction-v4": 24}


def digest(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(value, output, indent=2)
        output.write("\n")


def values_stats(values):
    ordered = sorted(values)
    return {
        "samples": len(ordered),
        "median": median(ordered) if ordered else None,
        "p95": ordered[ceil(0.95 * len(ordered)) - 1] if ordered else None,
    }


def run_child(argv, prefix, timeout=None, receipt_is_stdout=False):
    started = perf_counter()
    try:
        result = subprocess.run(
            [str(arg) for arg in argv], capture_output=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as error:
        elapsed = perf_counter() - started
        if error.stdout:
            prefix.with_suffix(".partial-stdout.log").write_bytes(error.stdout)
        if error.stderr:
            prefix.with_suffix(".partial-stderr.log").write_bytes(error.stderr)
        return {"status": "outer_timeout", "outer_wall_s": elapsed}
    elapsed = perf_counter() - started
    if result.stdout:
        suffix = ".json" if receipt_is_stdout else ".stdout.log"
        prefix.with_suffix(suffix).write_bytes(result.stdout)
    if result.stderr:
        prefix.with_suffix(".stderr.log").write_bytes(result.stderr)
    return {"status": "exited", "code": result.returncode, "outer_wall_s": elapsed}


def variant(args, binary, directory):
    receipted = {}
    development = directory / "development"
    receipted["development"] = run_child([
        sys.executable, "-B", args.benchmark_native, "--binary", binary,
        "--artifact", args.development, "--expect-fingerprint", args.development_fingerprint,
        "--roster", args.roster, "--suite", "controlled", "--policy", "bounded-tactics-v2",
        "--seed", 6_240_000, "--warmups", 1, "--samples", 2,
        "--max-decisions", 12_000, "--max-ms", 30_000, "--timeout", args.case_timeout,
        "--output", development.with_suffix(".json"),
    ], development)
    for format_name, seed in (("duel", 6_173_001), ("pod", 6_173_002)):
        decks = ["--deck", "Cliff runners", "--deck", "Wing patrol"]
        if format_name == "pod":
            decks += decks
        name = f"legacy-{format_name}"
        receipted[name] = run_child([
            binary, "play", "--artifact", args.combat, "--format", format_name, *decks,
            "--seed", seed, "--first", 0, "--life", 40, "--policy", "bounded-aggro-v1.1",
            "--games", 12, "--jobs", 1, "--max-decisions", 8_000, "--max-ms", 30_000,
        ], directory / name, timeout=args.legacy_timeout, receipt_is_stdout=True)
    if args.interaction is not None:
        interaction = directory / "interaction-v4"
        receipted["interaction-v4"] = run_child([
            sys.executable, "-B", args.benchmark_native, "--binary", binary,
            "--artifact", args.interaction, "--expect-fingerprint", args.interaction_fingerprint,
            "--roster", args.interaction_roster, "--suite", "interaction", "--policy", "bounded-context-v4",
            "--seed", 6_622_000, "--warmups", 1, "--samples", 2,
            "--max-decisions", 12_000, "--max-ms", 30_000, "--timeout", args.case_timeout,
            "--output", interaction.with_suffix(".json"),
        ], interaction)
    return receipted


def indexed_attempts(cases, type_of_outcome):
    measured = {}
    for case in cases:
        for stage, row in case.rows:
            if stage != "measured":
                continue
            identity = (case.label, row["index"], row["seed"])
            if identity in measured:
                raise ValueError(f"duplicate measured attempt {identity}")
            measured[identity] = {
                "format": case.metadata["setup"]["format"],
                "decks": case.metadata["setup"]["decks"],
                "outcome": type_of_outcome(row),
                "total_ms": row["total_ms"],
                "execute_ms": row["execute_ms"],
                "execute_us_per_accepted": 1000 * row["execute_ms"] / row["accepted"] if row["accepted"] else None,
                "process_cpu_ms": row.get("process_cpu_ms"),
            }
    return measured


def compare_group(name, before, after, load, runs, outcome, compare_receipts):
    baseline, candidate = load(before), load(after)
    old, new = runs(baseline), runs(candidate)
    issues = []
    if any(
        case.metadata.get("timing_feature_compiled") is not False
        or case.metadata.get("instrumented") is not False
        or case.metadata.get("profile") != "optimized"
        for case in (*old, *new)
    ):
        issues.append("at least one group did not use a clean optimized executable")
    comparison = compare_receipts(name, before, after)
    if not comparison["equivalent_aggregates"]:
        issues.append("paired outcome or workload drift")
    expected = STARTS[name]
    for cases in (old, new):
        rows = [row for case in cases for _, row in case.rows]
        if len(rows) != expected or any(row["outcome"]["status"] not in TERMINAL for row in rows):
            issues.append("a scheduled start was incomplete or nonterminal")
            break
    left, right = indexed_attempts(old, outcome), indexed_attempts(new, outcome)
    samples = []
    for identity in sorted(left.keys() | right.keys()):
        a, b = left.get(identity), right.get(identity)
        sample = {"case": identity[0], "index": identity[1], "seed": identity[2], "A": a, "B": b}
        if not issues and a and b and a["outcome"]["outcome"]["status"] in TERMINAL:
            sample["delta_total_ms"] = b["total_ms"] - a["total_ms"]
            sample["B_over_A_total"] = b["total_ms"] / a["total_ms"] if a["total_ms"] else None
        samples.append(sample)
    return {
        "name": name,
        "valid_clean_pair": not issues,
        "issues": issues,
        "before_sha256": digest(before),
        "after_sha256": digest(after),
        "comparison": comparison,
        "paired_measured": samples,
    }


def summarize(blocks, group_names):
    answer = {}
    for name in group_names:
        selected = [block["groups"][name] for block in blocks]
        if any(not group.get("valid_clean_pair") for group in selected):
            answer[name] = {"comparable": False}
            continue
        formats = {}
        for format_name in selected[0]["comparison"]["before"]["format"]:
            samples = [
                row for group in selected for row in group["paired_measured"]
                if "delta_total_ms" in row and row["A"]["format"] == format_name
            ]
            old = [group["comparison"]["before"]["format"][format_name]["total_ms"]["p50"]
                   for group in selected]
            new = [group["comparison"]["after"]["format"][format_name]["total_ms"]["p50"]
                   for group in selected]
            formats[format_name] = {
                "unique_case_seeds": len({(row["case"], row["seed"]) for row in samples}),
                "paired_observations": len(samples),
                "A_total_ms": values_stats([row["A"]["total_ms"] for row in samples]),
                "B_total_ms": values_stats([row["B"]["total_ms"] for row in samples]),
                "A_execute_us_per_accepted": values_stats([
                    row["A"]["execute_us_per_accepted"] for row in samples
                    if row["A"]["execute_us_per_accepted"] is not None
                ]),
                "B_execute_us_per_accepted": values_stats([
                    row["B"]["execute_us_per_accepted"] for row in samples
                    if row["B"]["execute_us_per_accepted"] is not None
                ]),
                "paired_delta_total_ms": values_stats([row["delta_total_ms"] for row in samples]),
                "paired_B_over_A_total": values_stats([
                    row["B_over_A_total"] for row in samples if row["B_over_A_total"] is not None
                ]),
                "block_A_p50_min_max": [min(old), max(old)] if old and None not in old else None,
                "block_B_p50_min_max": [min(new), max(new)] if new and None not in new else None,
            }
        answer[name] = {"comparable": True, "format": formats}
    return answer


def variant_rate(comparisons, field, elapsed):
    reports = [
        comparison["comparison"][field]
        for comparison in comparisons.values() if "comparison" in comparison
    ]
    accounted = len(reports) == len(comparisons)
    completed = sum(
        details["completed"] for report in reports for details in report["format"].values()
    )
    cpu = [report["cpu_seconds"] for report in reports]
    native_cpu = sum(cpu) if accounted and all(value is not None for value in cpu) else None
    return {
        "reported_all_groups": accounted,
        "reported_measured_completions": completed,
        "actual_interval_s_including_start_and_warmup": elapsed,
        "reported_native_cpu_s": native_cpu,
        "measured_per_actual_wall_second": completed / elapsed if accounted and elapsed else None,
        "measured_per_reported_cpu_second": completed / native_cpu if native_cpu else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--before-bin", type=Path, required=True)
    parser.add_argument("--after-bin", type=Path, required=True)
    parser.add_argument("--before-sha256", required=True)
    parser.add_argument("--after-sha256", required=True)
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--development-sha256", required=True)
    parser.add_argument("--development-fingerprint", required=True)
    parser.add_argument("--combat", type=Path, required=True)
    parser.add_argument("--combat-sha256", required=True)
    parser.add_argument("--roster", type=Path, required=True)
    parser.add_argument("--interaction", type=Path)
    parser.add_argument("--interaction-sha256")
    parser.add_argument("--interaction-fingerprint")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--case-timeout", type=float, default=120)
    parser.add_argument("--legacy-timeout", type=float, default=390)
    args = parser.parse_args()
    if min(args.case_timeout, args.legacy_timeout) <= 0:
        parser.error("timeouts must be positive")
    skill = args.repo.resolve() / ".agents/skills/native-migration/scripts"
    args.benchmark_native = skill / "benchmark_native.py"
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(skill))
    from compare_benchmarks import compare_receipts, load, outcome, runs

    interaction = (args.interaction, args.interaction_sha256, args.interaction_fingerprint)
    if any(interaction) and not all(interaction):
        parser.error("interaction requires exact pack path, checksum, and fingerprint")
    if args.interaction is not None:
        args.interaction_roster = skill.parent / "assets" / "interaction-decks.json"
        if digest(args.interaction_roster) != INTERACTION_ROSTER_SHA256:
            parser.error("interaction roster differs from the original four-deck scope")
    pinned = {}
    inputs = (
        ("before_bin", args.before_sha256), ("after_bin", args.after_sha256),
        ("development", args.development_sha256), ("combat", args.combat_sha256),
    )
    if args.interaction is not None:
        inputs += (("interaction", args.interaction_sha256),)
    for field, expected in inputs:
        path = getattr(args, field).resolve()
        actual = digest(path)
        if actual != expected.lower():
            parser.error(f"{field} digest mismatch")
        pinned[field] = {"path": str(path), "sha256": actual}
        setattr(args, field, path)
    if args.before_sha256.lower() == args.after_sha256.lower():
        parser.error("ABBA requires distinct before/after binaries")
    args.roster = args.roster.resolve()
    out = args.output_dir.resolve()
    out.mkdir(parents=True)
    groups = ("development", "legacy-duel", "legacy-pod")
    if args.interaction is not None:
        groups += ("interaction-v4",)
    blocks = []
    binaries = {"A": args.before_bin, "B": args.after_bin}
    for number, order in enumerate(("AB", "BA"), start=1):
        directory = out / f"block-{number}-{order}"
        directory.mkdir()
        started_at = datetime.now(timezone.utc).isoformat()
        started = perf_counter()
        records = {}
        intervals = {}
        for side in order:
            branch = directory / side
            branch.mkdir()
            side_started = perf_counter()
            records[side] = variant(args, binaries[side], branch)
            intervals[side] = perf_counter() - side_started
        interval = perf_counter() - started
        ended_at = datetime.now(timezone.utc).isoformat()
        comparisons = {}
        for group in groups:
            try:
                comparisons[group] = compare_group(
                    group, directory / "A" / f"{group}.json", directory / "B" / f"{group}.json",
                    load, runs, outcome, compare_receipts,
                )
            except (ValueError, TypeError, KeyError, OSError) as error:
                comparisons[group] = {"name": group, "valid_clean_pair": False, "detail": str(error)}
        block = {
            "order": order, "started_at_utc": started_at, "ended_at_utc": ended_at,
            "actual_interval_s": interval, "variant_outer_intervals_s": intervals,
            "child_receipts": records, "groups": comparisons,
            "variant_rates": {
                "A": variant_rate(comparisons, "before", intervals["A"]),
                "B": variant_rate(comparisons, "after", intervals["B"]),
            },
        }
        save(directory / "comparison.json", block)
        blocks.append(block)
    summary = summarize(blocks, groups)
    result = {
        "schema": 1, "inputs": pinned, "roster_sha256": digest(args.roster),
        "development_fingerprint": args.development_fingerprint, "paired_blocks": ["AB", "BA"],
        "summary": summary,
    }
    if args.interaction is not None:
        result["interaction_roster_sha256"] = INTERACTION_ROSTER_SHA256
        result["interaction_fingerprint"] = args.interaction_fingerprint
    save(out / "summary.json", result)
    return 0 if all(group["comparable"] for group in summary.values()) else 3


if __name__ == "__main__":
    raise SystemExit(main())
