"""Measure the pinned Python command and record staging on identical retained offers."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import monotonic, perf_counter_ns, sleep
from unittest.mock import patch

from verify_priority_pass import capture_archive, pinned_priority


class RollBackBenchmark(Exception):
    """Restore the exact initial state between measured commands."""


def measure_reference(args):
    archive_windows = {row["frame"]["revision"]: row
                       for row in json.loads(args.windows.read_bytes())}
    cases = {row["after_checkpoint"]["revision"]: row
             for row in json.loads(args.submissions.read_bytes())}
    if args.sample_revision is not None:
        cases = {args.sample_revision: cases[args.sample_revision]}
    samples = []

    def measure(submit, service, original, principal, kwargs):
        from quorune.record import event_for_trace
        from quorune.record_checkpoint import _encode_record_checkpoint, _journal_encoder

        session = service.session
        engine = session.engine
        revision = engine.state.revision + 1
        if revision not in cases:
            return
        fixture = archive_windows[revision]
        expected = cases[revision]
        if original.action_id != expected["request"]["action_id"] or principal != expected["principal"]:
            raise ValueError("The reference command differs from its Rust fixture")
        window = fixture["frame"]
        replay_input = {key: getattr(original, key) for key in (
            "protocol_version", "game_id", "command_id", "decision_id", "action_id",
            "capability", "expected_view_revision", "choices",
        )}
        wire = json.dumps(replay_input, ensure_ascii=False, separators=(",", ":")).encode()
        commands, decisions, events, opportunities = (
            len(session.commands), len(session.decisions), len(engine.state.events), len(engine.state.action_opportunities)
        )
        plan = deepcopy(session.plans)
        status, pause = session.record_status, session.pause_reason
        encode = _journal_encoder()
        durations = []

        def recorded_offers(owner, seat):
            if owner is not engine or seat != window["seat"]:
                raise ValueError(f"Unexpected legal-offer read in archived command: {seat}")
            # Match the native frame, which begins after the legal-offer
            # read and therefore includes its diagnostic counters.
            if window["optimization"]:
                owner.state.players[seat].stats["decision_optimization"] = dict(window["optimization"])
            return fixture["offers"]

        with patch.object(type(engine), "_priority_action_hints", recorded_offers):
            for trial in range(args.repeats + 1):
                if trial == 1 and args.ready:
                    args.ready.touch()
                    deadline = monotonic() + 120
                    while not args.start.exists():
                        if monotonic() >= deadline:
                            raise TimeoutError("The synchronized workload did not start")
                        sleep(0.002)
                try:
                    with engine.transaction():
                        start = perf_counter_ns()
                        envelope = type(original).from_mapping(json.loads(wire))
                        receipt = submit(service, envelope, principal=principal, **kwargs)
                        current = engine.state
                        state_hash, checkpoint = _encode_record_checkpoint(current, externalize_opportunities=True)
                        checkpoint = b"".join(checkpoint)
                        rows = [session.commands[-1], session.decisions[-1], *current.action_opportunities[opportunities:]]
                        rows.extend(row for event in current.events[events:]
                                    if (row := event_for_trace(event, current.config.trace_level, copy_values=False)) is not None)
                        journal = b"".join((encode(row) + "\n").encode("utf-8") for row in rows)
                        elapsed_ns = perf_counter_ns() - start
                        if not receipt.ok or state_hash != expected["after_state_hash"] or not checkpoint or not journal:
                            after = current.to_dict(include_ephemeral=False)
                            reference = expected["after_checkpoint"]
                            fields = sorted(key for key in after.keys() | reference.keys() if after.get(key) != reference.get(key))
                            raise ValueError(f"The timed Python handoff diverged at revision {revision}: "
                                             f"receipt={receipt.code}, changed fields={fields!r}")
                        if trial:
                            durations.append(elapsed_ns)
                        raise RollBackBenchmark
                except RollBackBenchmark:
                    pass
                finally:
                    del session.commands[commands:]
                    del session.decisions[decisions:]
                    session.plans = deepcopy(plan)
                    session.record_status, session.pause_reason = status, pause
                    session.projector.state = engine.state
        samples.append({"revision": revision, "samples_ns": durations})

    prepare, _, _ = pinned_priority(args.repo, args.revision)
    if args.pure_python:
        sys.modules["_quorune_rules_native"] = None
    _, archive = capture_archive(args.harness, args.archive, args.provider, args.entropy, 7,
                                 args.output.parent, prepare, measure_pass=measure)
    if {case["revision"] for case in samples} != set(cases):
        raise ValueError("Benchmark missed a retained Rust handoff")
    result = {"runtime": "python" if args.pure_python else "python_with_kernels",
              "archive": archive, "python_version": sys.version,
              "submissions_sha256": sha256(args.submissions.read_bytes()).hexdigest(),
              "windows_sha256": sha256(args.windows.read_bytes()).hexdigest(),
              "samples": samples}
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "harness", "archive", "provider", "entropy", "submissions", "windows", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--repeats", type=int, required=True)
    parser.add_argument("--pure-python", action="store_true")
    parser.add_argument("--sample-revision", type=int)
    parser.add_argument("--ready", type=Path)
    parser.add_argument("--start", type=Path)
    options = parser.parse_args()
    if options.repeats < 1:
        parser.error("--repeats must be positive")
    if bool(options.ready) != bool(options.start) or (options.ready and options.sample_revision is None):
        parser.error("Synchronized runs require a single revision and both paths")
    options.output.parent.mkdir(parents=True, exist_ok=True)
    measure_reference(options)
