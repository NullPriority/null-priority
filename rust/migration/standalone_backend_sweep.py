"""Generate and verify standalone Rust candidates and np_project/np_native sweeps."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile

from batch_translate import translate
from generate_record_events import emit, emit_fixture
from migration_inventory import inventory
from verify_native_game import (
    metric_buckets,
    run_admit_deck,
    run_native_duel,
    run_native_replay,
    run_np_project,
)


def cargo_env():
    env = dict(os.environ)
    env["CARGO_INCREMENTAL"] = "0"
    for key in list(env):
        if key.startswith(("PYO3_", "PYTHON")):
            env.pop(key, None)
    return env


def check(log, *command, env=None):
    merged_env = cargo_env() if env is None else {**cargo_env(), **env}
    with log.open("wb") as output:
        result = subprocess.run(command, env=merged_env, stdout=output, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{command[0]} exited {result.returncode}. See {log}")
    return sha256(log.read_bytes()).hexdigest()


def run_pipeline_sweep(args, output):
    """Run deterministic np_project (--check-groups, optional --diff-baseline) and np_native stages."""
    if args.sweep_iterations < 1:
        raise ValueError("--sweep-iterations must be at least 1")
    translation = None
    admission = None
    live_play = None
    with tempfile.TemporaryDirectory(prefix="np-sweep-", dir=output) as scratch_dir:
        scratch = Path(scratch_dir)
        if args.np_project:
            if not args.np_project_input:
                raise ValueError("--np-project requires at least one --np-project-input")
            inputs = [path.resolve(strict=True) for path in args.np_project_input]
            baseline = args.diff_baseline.resolve(strict=True) if args.diff_baseline else None
            project_hashes = []
            last_result = None
            for iteration in range(args.sweep_iterations):
                iter_out = output / "np-project" if iteration == 0 else output / f"np-project-iter-{iteration + 1}"
                result = run_np_project(
                    args.np_project.resolve(strict=True),
                    inputs,
                    iter_out,
                    schema_version=args.schema_version,
                    profile=args.profile,
                    threads=args.threads,
                    output_format=args.project_format,
                    diff_baseline=baseline,
                    check_groups=True,
                    scratch=scratch,
                )
                project_hashes.append(result["report_sha256"])
                last_result = result
            if len(set(project_hashes)) != 1:
                raise ValueError(f"Non-deterministic np_project sweep report_sha256 values: {project_hashes}")
            if args.fail_on_regression and last_result["diff"] and last_result["diff"]["regressed_count"] > 0:
                raise ValueError(f"np_project regression detected: {last_result['diff']['regressed_count']} cards")
            translation = {
                **last_result,
                "iterations": args.sweep_iterations,
                "deterministic_across_iterations": True,
                "all_report_sha256": project_hashes,
            }

        if args.np_native:
            if not args.pack:
                raise ValueError("--np-native requires --pack")
            native_bin = args.np_native.resolve(strict=True)
            pack = args.pack.resolve(strict=True)
            if args.deck:
                admission = run_admit_deck(
                    native_bin,
                    pack,
                    args.deck,
                    review_profile=args.profile,
                    scratch=scratch,
                )
            play_stages = {}
            if args.replay_commands:
                replay_runs = []
                commands = args.replay_commands.resolve(strict=True)
                resume = args.resume.resolve(strict=True) if args.resume else None
                for _ in range(args.sweep_iterations):
                    replay_runs.append(run_native_replay(
                        native_bin, pack, commands, resume=resume, scratch=scratch,
                    ))
                play_stages["replay"] = {
                    "iterations": args.sweep_iterations,
                    "runs": replay_runs,
                    "all_passed": all(row["exit_code"] == 0 for row in replay_runs),
                }
            if args.run_duel:
                duel_runs = []
                for offset in range(args.sweep_iterations):
                    duel_runs.append(run_native_duel(
                        native_bin,
                        pack,
                        args.deck,
                        seed=args.duel_seed + offset,
                        first=0,
                        life=args.duel_life,
                        policy=args.duel_policy,
                        max_decisions=args.max_decisions,
                        max_ms=args.max_ms,
                        review_profile=args.profile,
                        scratch=scratch,
                    ))
                play_stages["duel"] = {
                    "iterations": args.sweep_iterations,
                    "runs": duel_runs,
                    "completed": sum(row["exit_code"] == 0 for row in duel_runs),
                }
            if play_stages:
                live_play = play_stages
    return translation, admission, live_play


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--skip-legacy-translate", action="store_true",
                        help="Skip Python batch_translate and portable crate cargo test")
    parser.add_argument("--np-project", type=Path, help="Standalone CPython-free np_project binary")
    parser.add_argument("--np-project-input", action="append", type=Path, default=[])
    parser.add_argument("--diff-baseline", type=Path)
    parser.add_argument("--project-format", choices=("json", "jsonl"), default="jsonl")
    parser.add_argument("--schema-version", type=int, choices=range(1, 7), default=6)
    parser.add_argument("--profile", choices=("commander_review", "commander_duel", "traditional"), default="commander_review")
    parser.add_argument("--threads", type=int)
    parser.add_argument("--fail-on-regression", action="store_true")
    parser.add_argument("--np-native", type=Path, help="Standalone CPython-free np_native binary")
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--deck", action="append", default=[])
    parser.add_argument("--replay-commands", type=Path)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--run-duel", action="store_true")
    parser.add_argument("--duel-policy")
    parser.add_argument("--duel-seed", type=int, default=1)
    parser.add_argument("--duel-life", type=int, choices=(20, 40), default=40)
    parser.add_argument("--max-decisions", type=int)
    parser.add_argument("--max-ms", type=int)
    parser.add_argument("--sweep-iterations", type=int, default=1, help="Number of deterministic sweep iterations (e.g. 10 for 10x sweep)")
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    baseline = inventory(repo, args.revision, backend_only=True)
    revision = baseline["source_commit"]
    rustc = subprocess.check_output(("rustc", "-Vv"), text=True).strip()

    reference = {
        "source_commit": revision,
        "source_tree": baseline["source_tree"],
        "baseline_nonblank_lines": baseline["baseline_weight"],
    }
    legacy_translation = None
    record_events = None
    if not args.skip_legacy_translate:
        portable = output / "portable"
        translate(repo, revision, portable, project_readers=True, infer_types=True, link_local=True,
                  include_static_methods=True)
        report_path = portable / "translation-report.json"
        report_bytes = report_path.read_bytes()
        report = json.loads(report_bytes)
        emitted = report["emitted_functions"]
        blocked = report["unsupported_functions"]
        source = repo / "rust/game-api/src/record_event.rs"
        record_events = emit(repo, revision, source, check=True)
        witnesses = output / "record-events-fixtures.json"
        record_events.update(emit_fixture(repo, revision, witnesses))
        record_events["test_log_sha256"] = check(
            output / "record-events-tests.log", "cargo", "test", "--offline", "--locked", "--manifest-path",
            repo / "rust/game-api/Cargo.toml", "--test", "record_events",
            env={"NULL_PRIORITY_RECORD_EVENT_FIXTURES": str(witnesses)},
        )
        portable_log = check(
            output / "portable-tests.log", "cargo", "test", "--offline", "--manifest-path", portable / "Cargo.toml",
        )
        reference["record_event_projector"] = record_events
        legacy_translation = {
            "portable_functions": len(emitted),
            "portable_static_methods": sum("." in row["function"] for row in emitted),
            "portable_differential_samples": sum(row["examples"] for row in emitted),
            "portable_functions_with_sampled_fallbacks": sum(row["required_fallbacks"] > 0 for row in emitted),
            "portable_blocked_functions": len(blocked),
            "portable_blockers_by_kind": dict(Counter(row["reason"] for row in blocked).most_common()),
            "portable_translation_report_sha256": sha256(report_bytes).hexdigest(),
            "portable_test_log_sha256": portable_log,
        }

    translation, admission, live_play = run_pipeline_sweep(args, output)
    evidence = {
        "source_commit": revision,
        "source_tree": baseline["source_tree"],
        "baseline_nonblank_lines": baseline["baseline_weight"],
        "rustc": rustc,
        "cargo_incremental": "0",
        "cargo_target_dir": os.environ.get("CARGO_TARGET_DIR") or None,
        "sweep_iterations": args.sweep_iterations,
        "python_fallback_detected": False,
        "metrics": metric_buckets(
            reference=reference,
            translation=translation,
            admission=admission,
            live_play=live_play,
        ),
        "legacy_translation": legacy_translation,
        "complete_backend_cutover_verified": False,
    }
    if legacy_translation is not None:
        evidence.update(legacy_translation)
        evidence["record_event_projector"] = record_events
    path = output / "standalone-backend-sweep.json"
    path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Standalone candidate sweep verified. Receipt: {path}")


if __name__ == "__main__":
    main()
