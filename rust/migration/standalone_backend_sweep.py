"""Generate and verify standalone Rust candidates from a pinned backend."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from batch_translate import translate
from generate_record_events import emit, emit_fixture
from migration_inventory import inventory


def check(log, *command, env=None):
    with log.open("wb") as output:
        result = subprocess.run(command, env=env, stdout=output, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{command[0]} exited {result.returncode}. See {log}")
    return sha256(log.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    baseline = inventory(repo, args.revision, backend_only=True)
    revision = baseline["source_commit"]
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
        env={**os.environ, "NULL_PRIORITY_RECORD_EVENT_FIXTURES": str(witnesses)},
    )
    portable_log = check(
        output / "portable-tests.log", "cargo", "test", "--offline", "--manifest-path", portable / "Cargo.toml",
    )
    rustc = subprocess.check_output(("rustc", "-Vv"), text=True).strip()
    evidence = {
        "source_commit": revision,
        "source_tree": baseline["source_tree"],
        "baseline_nonblank_lines": baseline["baseline_weight"],
        "rustc": rustc,
        "portable_functions": len(emitted),
        "portable_static_methods": sum("." in row["function"] for row in emitted),
        "portable_differential_samples": sum(row["examples"] for row in emitted),
        "portable_functions_with_sampled_fallbacks": sum(row["required_fallbacks"] > 0 for row in emitted),
        "portable_blocked_functions": len(blocked),
        "portable_blockers_by_kind": dict(Counter(row["reason"] for row in blocked).most_common()),
        "portable_translation_report_sha256": sha256(report_bytes).hexdigest(),
        "portable_test_log_sha256": portable_log,
        "record_event_projector": record_events,
        "complete_backend_cutover_verified": False,
    }
    path = output / "standalone-backend-sweep.json"
    path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Standalone candidate sweep verified. Receipt: {path}")


if __name__ == "__main__":
    main()
