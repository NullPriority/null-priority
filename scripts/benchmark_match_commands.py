from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
from pathlib import Path
from random import Random
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

if __package__:
    from scripts.tooling_io import read_json, sha256_file as sha256, write_json as _tooling_write_json
else:
    from pathlib import Path as _ToolingPath
    import sys as _tooling_sys
    _tooling_dir = str(_ToolingPath(__file__).resolve().parent)
    if _tooling_dir not in _tooling_sys.path:
        _tooling_sys.path.insert(0, _tooling_dir)
    from tooling_io import read_json, sha256_file as sha256, write_json as _tooling_write_json


def write_json(path: Path, payload):
    _tooling_write_json(path, payload, compact=True, mkdir=False)


def source_fingerprint(source: Path) -> str:
    """Attest tracked changes and newly added source without including ignored match data."""
    changed = hashlib.sha256(subprocess.check_output(["git", "diff", "--binary", "HEAD"], cwd=source))
    paths = subprocess.check_output(["git", "ls-files", "-z", "--others", "--exclude-standard"], cwd=source)
    for path in filter(None, paths.split(b"\0")):
        changed.update(path + b"\0")
        changed.update(bytes.fromhex(sha256(source / path.decode("utf-8"))))
    return changed.hexdigest()


def digest(value) -> str:
    from quorune.util import stable_json_bytes

    return hashlib.sha256(stable_json_bytes(value)).hexdigest()


def prepare(database, source: Path, plan: Path, destination: Path):
    from quorune.record import ENGINE_VERSION, RECORD_SCHEMA_VERSION, _read_jsonl, semantics_fingerprint
    from quorune.record_checkpoint import checkpoint_state
    from quorune.record_rewind import _restore_boundary
    from quorune.record_trust import verified_replay_inputs

    if destination.exists():
        raise ValueError("Choose a new directory for the private benchmark fixture.")
    cases = read_json(plan)
    names = [case["name"] for case in cases]
    if not cases or len(set(names)) != len(names) or any(
        not name or not name.replace("-", "").isascii() or not name.replace("-", "").isalnum() for name in names
    ):
        raise ValueError("Use unique alphanumeric case names with optional hyphens.")
    manifest, semantics = verified_replay_inputs(
        source, semantics_path=None, record_schema=RECORD_SCHEMA_VERSION,
        engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint,
    )
    commands = _read_jsonl(source / "commands.jsonl")
    events = _read_jsonl(source / "events.jsonl")
    destination.mkdir(parents=True)
    for case in cases:
        revision = case["revision"]
        [index] = [i for i, row in enumerate(commands)
                   if (row.get("client_receipt") or {}).get("state_revision") == revision]
        command = commands[index]
        print(f"Preparing {case['name']} at revision {revision}", file=sys.stderr, flush=True)
        engine, before = _restore_boundary(source, database, manifest, semantics, commands, index)
        if before != command["before_state_hash"]:
            raise ValueError(f"Recorded input hash mismatch for {case['name']}.")
        sequence = engine.state.event_sequence
        end = (command.get("client_receipt") or {}).get("event_ids", ())
        recorded = [row for row in events if sequence < row["id"] <= max(end, default=sequence)]
        write_json(destination / f"{case['name']}.json", {
            "state": checkpoint_state(engine.state), "command": command,
            "history": [row for row in events if row["id"] <= sequence], "expected_events": recorded,
        })
    (destination / "semantics.json").write_bytes((source / "semantics.json").read_bytes())
    write_json(destination / "manifest.json", manifest)
    write_json(destination / "suite.json", {"version": 1, "catalog_sha256": sha256(database.path), "cases": cases})


def measured(work, *args, **kwargs):
    elapsed, cpu = perf_counter_ns(), process_time_ns()
    result = work(*args, **kwargs)
    return result, {"wall_ms": (perf_counter_ns() - elapsed) / 1_000_000,
                    "cpu_ms": (process_time_ns() - cpu) / 1_000_000}


def project(database, engine):
    from quorune.projection import ProjectionCursor
    from quorune.session import _state_projector

    projector = _state_projector(database, engine)
    epoch = object()
    packets = []
    for principal in (*[f"pilot:{seat}" for seat in engine.state.turn_order], "spectator", "spectator"):
        packet = projector.packet(principal, ProjectionCursor(), force_full=True, observation_epoch=epoch)
        if packet.get("decision"):
            packet["decision"].pop("cap", None)
        packets.append(packet)
    return digest(packets)


def persist(engine, path: Path):
    from quorune.record_checkpoint import _atomic_checkpoint, _encode_record_checkpoint

    state_hash, parts = _encode_record_checkpoint(engine.state, externalize_opportunities=True)
    _atomic_checkpoint(path, parts)
    return state_hash


def run_one(database, manifest, semantics, fixture, checkpoint: Path):
    from quorune.record import _apply_replay_commands, _restore_replay_engine, event_for_trace, event_from_record
    from quorune.record_checkpoint import authoritative_state_hash

    command = fixture["command"]
    engine = _restore_replay_engine(database, deepcopy(fixture["state"]), semantics, manifest)
    engine.state.events = [event_from_record(row) for row in fixture["history"]]
    if authoritative_state_hash(engine.state) != command["before_state_hash"]:
        raise ValueError("The prepared starting state changed.")
    event_start = len(engine.state.events)
    (_, after), rules = measured(
        _apply_replay_commands, engine, [command], semantics, verify=True,
        capability_profile=str(manifest["format"]["review_profile"]),
        require_runtime_provenance=manifest.get("runtime_trust") is not None,
    )
    actual = [row for event in engine.state.events[event_start:]
              if (row := event_for_trace(event, manifest["trace_level"])) is not None]
    if actual != fixture["expected_events"]:
        raise ValueError(f"Event replay differs at revision {engine.state.revision}.")
    view_hash, projection = measured(project, database, engine)
    checkpoint_hash, checkpoint_time = measured(persist, engine, checkpoint)
    if after != command["after_state_hash"] or checkpoint_hash != after:
        raise ValueError("The verified rules state and written checkpoint disagree.")
    return {"verified_rules": rules, "seat_projections": projection, "checkpoint_write": checkpoint_time,
            "proof": {"state": after, "events": digest(actual), "projection": view_hash}}


def run(database, source: Path, fixture: Path, output: Path, rounds: int, reference: Path | None):
    from quorune.native_rules import native
    from quorune.record import ENGINE_VERSION, RECORD_SCHEMA_VERSION, semantics_fingerprint
    from quorune.record_trust import verified_replay_inputs

    suite_path = fixture / "suite.json"
    suite = read_json(suite_path)
    catalog = sha256(database.path)
    if catalog != suite["catalog_sha256"]:
        raise ValueError("The catalog differs from the frozen benchmark fixture.")
    manifest, semantics = verified_replay_inputs(
        fixture, semantics_path=None, record_schema=RECORD_SCHEMA_VERSION,
        engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint,
    )
    names = [case["name"] for case in suite["cases"]]
    fixtures = {name: read_json(fixture / f"{name}.json") for name in names}
    signature = digest([(path.name, sha256(path)) for path in sorted(fixture.glob("*.json"))])
    baseline = read_json(reference) if reference is not None else None
    if baseline is not None and (baseline["fixture"] != signature or baseline["rounds"] != rounds):
        raise ValueError("The reference uses different inputs or repeat counts.")
    samples = {name: [] for name in names}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix="match-benchmark-") as folder:
        checkpoint = Path(folder) / "checkpoint.json"
        for round_number in range(rounds):
            order = names.copy()
            Random(round_number).shuffle(order)
            for name in order:
                print(f"Round {round_number + 1}/{rounds} {name}", file=sys.stderr, flush=True)
                trial = run_one(database, manifest, semantics, fixtures[name], checkpoint)
                if baseline is not None and trial["proof"] != baseline["cases"][name]["proof"]:
                    raise ValueError(f"Projection, event, or state proof differs from the reference for {name}.")
                samples[name].append(trial)
    cases = {}
    for name, trials in samples.items():
        proof = trials[0]["proof"]
        if any(trial["proof"] != proof for trial in trials):
            raise ValueError(f"Inconsistent replay proofs across rounds for {name}.")
        median = {phase: {metric: statistics.median(trial[phase][metric] for trial in trials)
                          for metric in ("wall_ms", "cpu_ms")}
                  for phase in ("verified_rules", "seat_projections", "checkpoint_write")}
        cases[name] = {"median": median, "proof": proof, "samples": trials}
    total = {metric: sum(median[metric] for case in cases.values() for median in case["median"].values())
             for metric in ("wall_ms", "cpu_ms")}
    report = {"fixture": signature, "catalog_sha256": catalog, "rounds": rounds, "cases": cases, "total_medians": total,
              "source": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip(),
              "native_sha256": sha256(Path(native.__file__)),
              "source_changes_sha256": source_fingerprint(source),
              "driver_sha256": sha256(Path(__file__))}
    if baseline is not None:
        report["improvement_pct"] = {metric: 100 * (1 - total[metric] / baseline["total_medians"][metric]) for metric in total}
    write_json(output, report)


def main():
    parser = argparse.ArgumentParser(description="Benchmark verified rules, projections, and checkpoint writes from frozen match states.")
    parser.add_argument("--source", type=Path, required=True, help="Worktree containing the Python rules to run")
    parser.add_argument("--db", type=Path, required=True, help="Pinned card catalog for the saved match")
    parser.add_argument("--fixture", type=Path, required=True, help="Private directory for frozen benchmark cases")
    subcommands = parser.add_subparsers(dest="command", required=True)
    capture = subcommands.add_parser("prepare")
    capture.add_argument("--record", type=Path, required=True)
    capture.add_argument("--plan", type=Path, required=True, help="JSON list of case names and recorded revisions")
    bench = subcommands.add_parser("run")
    bench.add_argument("--rounds", type=int, default=3)
    bench.add_argument("--output", type=Path, required=True)
    bench.add_argument("--reference", type=Path, help="Verify baseline proofs and report the change in medians")
    args = parser.parse_args()
    sys.path.insert(0, str(args.source.resolve()))
    from quorune.carddb import CardDatabase
    from quorune.rules.evidence import _capability_validation_snapshot

    with CardDatabase(args.db) as database, _capability_validation_snapshot():
        if args.command == "prepare":
            prepare(database, args.record, args.plan, args.fixture)
        else:
            if args.rounds < 1:
                parser.error("--rounds must be positive")
            run(database, args.source, args.fixture, args.output, args.rounds, args.reference)


if __name__ == "__main__":
    main()
