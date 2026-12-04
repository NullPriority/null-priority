"""Capture exact reference priority transitions for the standalone rules owner."""

import argparse
import ast
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any, Mapping
from unittest.mock import patch

from verify_record_save import source_at


class GameRuleError(ValueError):
    pass


class StateInvariantError(RuntimeError):
    pass


def pinned_priority(repo, revision):
    files = {
        "quorune/turn_priority_owner.py": ("TurnPriorityDecisionOwner", "prepare_priority_pass"),
        "quorune/engine.py": ("CommanderEngine", "_next_active_after"),
        "quorune/turn_priority_model.py": ("PriorityPassPlan", None),
    }
    namespace = dict(GameRuleError=GameRuleError, StateInvariantError=StateInvariantError,
                     dataclass=dataclass, asdict=asdict, Any=Any, Mapping=Mapping)
    digests = {}
    for name, (class_name, method) in files.items():
        source = source_at(repo, revision, name)
        tree = ast.parse(source)
        declaration = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
        if method is not None:
            declaration = next(node for node in declaration.body if isinstance(node, ast.FunctionDef) and node.name == method)
        head = [node for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == "__future__"]
        exec(compile(ast.Module(body=[*head, declaration], type_ignores=[]), name, "exec"), namespace)
        digests[name] = sha256(source).hexdigest()
    return namespace["prepare_priority_pass"], namespace["_next_active_after"], digests


def fixture(seat, current, passes, order, active, stack, automatic, prepare):
    source = dict(actor=seat, current=current, passes=passes, order=order, active=active,
                  stack_waiting=stack, automatic=automatic)
    try:
        plan = prepare()
    except GameRuleError:
        return {**source, "error": "SeatDoesNotHavePriority"}
    except StateInvariantError:
        return {**source, "error": "DuplicatePass"}
    except ValueError:
        return {**source, "error": "InvalidSeat"}
    return {
        **source,
        "next_seat": plan.next_seat,
        "remaining_passes": [] if plan.round_complete else list(plan.passes),
        "followup": ("ResolveStack" if plan.stack_waiting else "AdvanceStep") if plan.round_complete else "GivePriority",
        "event_summary": None if automatic else f"{seat} passed priority.",
    }


def synthetic(prepare, next_after):
    for seat, current, passes, order, active, stack, auto in (
        ("A", "A", [], ["A", "B", "C"], ["A", "B", "C"], False, False),
        ("A", "A", [], ["A", "B", "C"], ["A", "C"], True, False),
        ("C", "C", ["B"], ["A", "B", "C"], ["A", "B", "C"], False, True),
        ("C", "C", ["A", "B"], ["A", "B", "C"], ["A", "B", "C"], False, True),
        ("B", "B", ["A"], ["A", "B"], ["A", "B"], True, False),
        ("B", "B", ["A"], ["A", "B"], ["A", "B"], False, False),
        ("Z", "Z", [], ["A", "B"], ["A", "B"], False, False),
        ("B", "A", [], ["A", "B"], ["A", "B"], False, False),
        ("B", None, [], ["A", "B"], ["A", "B"], False, False),
        ("B", "B", ["B"], ["A", "B"], ["A", "B"], False, False),
        ("B", "B", ["A", "A"], ["A", "B"], ["A", "B"], False, False),
    ):
        state = SimpleNamespace(priority_player=current, priority_passes=passes, stack=[1] if stack else [],
                                turn_order=order, players={name: SimpleNamespace(in_game=name in active) for name in order})
        host = SimpleNamespace(state=state, active_seats=active)
        host._next_active_after = lambda name: next_after(host, name)
        yield fixture(seat, current, passes, order, active, stack, auto,
                      lambda: prepare(SimpleNamespace(state=state, host=host), seat))


def capture_archive(harness, archive, provider, entropy, commands, output, prepare, *,
                    observe_event=None, observe_pass=None, observe_window=None, measure_pass=None):
    """Run the exact retained replay and optionally observe its new rule events."""
    sys.path.insert(0, str(harness))
    import saved_games
    from trial_sources import reference_patch
    overlays = json.loads((archive / "exact-archived-overlay.json").read_bytes())
    evidence = json.loads((archive / "archive.json").read_bytes())
    if sha256(provider.read_bytes()).hexdigest() != evidence["patch_sha256"]:
        raise ValueError("The retained provider patch changed")
    for module, filename in overlays.items():
        if sha256(Path(filename).read_bytes()).hexdigest() != evidence["overlay"][module]:
            raise ValueError(f"The retained priority overlay changed in {module}")
    additions = {name: Path(path) for name, path in overlays.items()}
    load_original = saved_games.load_source
    cases = []

    from contextlib import ExitStack
    with ExitStack() as replacements, TemporaryDirectory(prefix="priority-archive-", dir=output) as folder:
        def load(app, scratch, source_patch):
            replacements.enter_context(patch.object(sys, "meta_path", [saved_games.Overlay(additions), *sys.meta_path]))
            report = load_original(app, scratch, reference_patch(source_patch, additions, scratch))
            from quorune.turn_priority_owner import TurnPriorityDecisionOwner

            original = TurnPriorityDecisionOwner.pass_priority

            def capture(owner, seat, *, automatic=False):
                state = owner.state
                snapshot = (state.priority_player, list(state.priority_passes), list(state.turn_order),
                            list(owner.host.active_seats), bool(state.stack))
                expected = fixture(seat, *snapshot, automatic, lambda: prepare(owner, seat))
                start = len(state.events)
                result = original(owner, seat, automatic=automatic)
                if expected["followup"] == "GivePriority":
                    assert state.priority_player == expected["next_seat"]
                    assert list(state.priority_passes) == expected["remaining_passes"]
                if not automatic:
                    event = state.events[start]
                    assert event.code == "priority.pass" and event.summary == expected["event_summary"]
                cases.append(expected)
                return result

            replacements.enter_context(patch.object(TurnPriorityDecisionOwner, "pass_priority", capture))
            if observe_window is not None:
                observe_windows(replacements, TurnPriorityDecisionOwner, observe_window)
            if observe_event is not None or observe_pass is not None or measure_pass is not None:
                from quorune.service import GameService

                submit = GameService.command

                def observed_submit(service, envelope, *, principal, **kwargs):
                    before = len(service.session.state.events)
                    action, kind = service._selected_action(principal, envelope.action_id)
                    if measure_pass is not None and kind == "priority" and (action or {}).get("action") == "pass":
                        measure_pass(submit, service, envelope, principal, kwargs)
                    if observe_pass is None or kind != "priority" or (action or {}).get("action") != "pass":
                        receipt = submit(service, envelope, principal=principal, **kwargs)
                    else:
                        from quorune.permissions import current_turn_controller
                        from quorune.record import authoritative_state_hash
                        from quorune.record_trust import semantics_fingerprint
                        from quorune.session import _observation_provenance

                        session = service.session
                        state = session.state
                        checkpoint = state.to_dict(include_ephemeral=False)
                        state_hash = authoritative_state_hash(checkpoint)
                        opportunity_count = len(state.action_opportunities)
                        actor = state.pending_decision.actors[0]
                        controller = current_turn_controller(state, actor)
                        actor_in_game = state.players[actor].in_game
                        journal_context = {
                            "prior_commands": len(session.commands),
                            "prior_decisions": len(session.decisions),
                            "semantics_fingerprint": semantics_fingerprint(session.engine.semantics),
                            "priority_window_holds": {seat: hold.to_dict() for seat, hold in
                                                      (kwargs.get("priority_window_holds") or {}).items()},
                            "rejected_attempts": session._prior_rejected_attempts(envelope.decision_id, principal),
                            "observation": _observation_provenance(session.cursors.get(principal)),
                        }
                        engine = type(session.engine)
                        dispatch = engine._dispatch_completed_decision
                        completed = []

                        def observe_dispatch(owner, decision):
                            if decision.decision_id == envelope.decision_id:
                                completed.append(decision.to_dict())
                            return dispatch(owner, decision)

                        with patch.object(engine, "_dispatch_completed_decision", observe_dispatch):
                            receipt = submit(service, envelope, principal=principal, **kwargs)
                        state = service.session.state
                        observe_pass({
                            "checkpoint": checkpoint, "state_hash": state_hash, "principal": principal,
                            "after_state_hash": authoritative_state_hash(state),
                            "after_checkpoint": state.to_dict(include_ephemeral=False),
                            "opportunities": list(state.action_opportunities[opportunity_count:]),
                            "journal_context": journal_context,
                            "command_journal": session.commands[-1],
                            "decision_journal": session.decisions[-1],
                            "controller": controller,
                            "actor_in_game": actor_in_game,
                            "request": {key: getattr(envelope, key) for key in (
                                "protocol_version", "game_id", "command_id", "decision_id",
                                "action_id", "expected_view_revision", "choices")},
                            "receipt": receipt.to_dict(),
                            "completed": completed,
                            "actor": actor,
                            "actor_state": state.players[actor].to_dict(),
                            "priority": state.priority_player,
                            "priority_passes": list(state.priority_passes),
                            "event_sequence": state.event_sequence,
                        }, state.events[before:])
                    if not receipt.ok:
                        raise ValueError("The retained command was rejected")
                    events = service.session.state.events[before:]
                    if tuple(event.event_id for event in events) != receipt.event_ids:
                        raise ValueError("The command receipt and authoritative events differ")
                    if observe_event is not None:
                        for event in events:
                            observe_event(event)
                    return receipt

                replacements.enter_context(patch.object(GameService, "command", observed_submit))
            return report

        replacements.enter_context(patch.object(saved_games, "load_source", load))
        report = saved_games.run(SimpleNamespace(case="late", patch=provider, entropy=entropy, count=commands,
                                                  trial="rust-priority-reference", timing_only=True, profile=0), Path(folder))
    if not cases:
        raise ValueError("The retained commands did not reach priority passing")
    return cases, {key: report[key] for key in ("checkpoint_sha256", "journal_sha256", "state_hash")}


def observe_windows(replacements, turn_owner, receiver):
    from copy import deepcopy
    from quorune.turn_priority_owner import current_turn_controller, land_play_permission_options, shared_type_doors_enabled

    signature = turn_owner.meaningful_action_signature
    record = turn_owner.record_action_opportunity
    pending = None

    def capture(owner, seat, hints=None):
        nonlocal pending
        state = owner.state
        if hints is not None and sys._getframe(1).f_code.co_name == "pump":
            controller = current_turn_controller(state, seat)
            hold = owner.window_holds.get(controller or seat)
            player = state.players[seat]
            frame = {
                key: getattr(state, key) for key in (
                    "revision", "event_sequence", "opportunity_sequence", "turn_sequence",
                    "priority_epoch", "active_player", "phase", "step")
            }
            frame.update(seat=seat, held=hold is not None and hold.matches(state, controller or seat),
                         auto_pass_empty=state.config.auto_pass_empty_priority,
                         manual_main=state.config.manual_active_main_phase,
                         special_actions=state.config.priority_special_actions_version == 1,
                         shared_rooms=shared_type_doors_enabled(state),
                         land_plays_remaining=len(land_play_permission_options(owner.host, seat)),
                         epochs={"stack": owner.yield_change_epoch("stack"), "public": owner.yield_change_epoch("public"),
                                 "draw": owner.yield_change_epoch("draw", seat),
                                 "action": owner.yield_change_epoch("action", seat)},
                         stack=[item.to_dict() for item in state.stack], yield_policy=player.yield_policy.to_dict(),
                         optimization=deepcopy(player.stats.get("decision_optimization", {})))
            pending = {"frame": frame, "offers": deepcopy(hints), "controller": controller,
                       "decision_counter": state.ref_counters.get("decision", 0)}
        return signature(owner, seat, hints)

    def collect(owner, seat, **kwargs):
        nonlocal pending
        row = record(owner, seat, **kwargs)
        if pending is not None:
            state = owner.state
            player = state.players[seat]
            if (pending["frame"]["seat"], pending["frame"]["opportunity_sequence"] + 1) != (seat, row["sequence"]):
                raise ValueError("Priority diagnostics were recorded outside the captured window")
            pending.update(opportunity=deepcopy(row), optimization=deepcopy(player.stats["decision_optimization"]),
                           yield_policy=player.yield_policy.to_dict(),
                           decision=state.pending_decision.to_dict() if state.pending_decision else None)
            receiver(pending)
            pending = None
        return row

    replacements.enter_context(patch.object(turn_owner, "meaningful_action_signature", capture))
    replacements.enter_context(patch.object(turn_owner, "record_action_opportunity", collect))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--harness", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--provider", type=Path)
    parser.add_argument("--entropy", type=Path)
    parser.add_argument("--commands", type=int, default=7)
    parser.add_argument("--verify-events", action="store_true",
                        help="Compare every new retained event against Rust's generated trace projection")
    parser.add_argument("--verify-submissions", action="store_true",
                        help="Compare retained manual-pass transitions and receipts")
    parser.add_argument("--verify-windows", action="store_true",
                        help="Compare retained next-window decisions, yields and opportunity journals")
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(("git", "-C", repo, "rev-parse", f"{args.revision}^{{commit}}")).decode().strip()
    prepare, next_after, digests = pinned_priority(repo, revision)
    cases = list(synthetic(prepare, next_after))
    synthetic_count = len(cases)
    archive_source = None
    supplied = (args.harness, args.archive, args.provider, args.entropy)
    if any(supplied) and not all(supplied):
        parser.error("The archived replay requires its harness, overlay, provider patch, and entropy file")
    if (args.verify_events or args.verify_submissions or args.verify_windows) and args.archive is None:
        parser.error("Event and submission verification require retained replay inputs")
    observer = observe_pass = None
    if args.verify_events or args.verify_submissions or args.verify_windows:
        sys.path.insert(0, str(repo / "rust/migration"))
        from generate_record_events import event_witness, reference_projector, write_witnesses

        record_source = source_at(repo, revision, "quorune/record.py")
        projector, levels, _ = reference_projector(record_source)
        events = []

        def observer(event):
            events.append(event_witness(event, projector, levels))

        submissions = []

        def receive_pass(data, new_events):
            data["events"] = [projector(event, "debug") for event in new_events]
            trace = data["checkpoint"].get("config", {}).get("trace_level", "standard")
            data["durable_events"] = [row for event in new_events if (row := projector(event, trace)) is not None]
            submissions.append(data)

        if args.verify_submissions:
            observe_pass = receive_pass

    windows = []
    observe_window = windows.append if args.verify_windows else None
    if args.archive:
        captured, archive_source = capture_archive(*supplied, args.commands, output, prepare,
                                                  observe_event=observer, observe_pass=observe_pass,
                                                  observe_window=observe_window)
        cases.extend(captured)
    path = output / "priority-fixtures.json"
    path.write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    tests = ["--test", "priority_execution"]
    environment = {**os.environ, "NULL_PRIORITY_PASS_FIXTURES": str(path)}
    observed_events = None
    if args.verify_events:
        if not events:
            raise ValueError("The retained commands did not emit any trace events")
        event_path = output / "retained-record-events.json"
        observed_events = write_witnesses(events, event_path)
        observed_events["reference_record_sha256"] = sha256(record_source).hexdigest()
        environment["NULL_PRIORITY_RECORD_EVENT_FIXTURES"] = str(event_path)
        tests.extend(("--test", "record_events"))
    verified_submissions = None
    if args.verify_submissions:
        if not submissions:
            raise ValueError("The retained commands did not execute a manual pass")
        submission_path = output / "retained-manual-pass-fixtures.json"
        verified_submissions = write_witnesses(submissions, submission_path, compact=True)
        verified_submissions["full_after_state_hash_verified"] = args.verify_windows
        verified_submissions["command_and_decision_rows_verified"] = args.verify_windows
        environment["NULL_PRIORITY_PASS_SUBMISSIONS"] = str(submission_path)
        tests.extend(("--test", "priority_submission"))
    verified_windows = None
    if args.verify_windows:
        if not windows:
            raise ValueError("The retained commands did not open an ordinary priority window")
        from generate_record_events import write_witnesses
        window_path = output / "retained-priority-windows.json"
        verified_windows = write_witnesses(windows, window_path)
        verified_windows["outcomes"] = {name: sum(window["opportunity"]["outcome"] == name for window in windows)
                                        for name in sorted({window["opportunity"]["outcome"] for window in windows})}
        environment["NULL_PRIORITY_WINDOW_FIXTURES"] = str(window_path)
        tests.extend(("--test", "priority_pump"))
    subprocess.run(("cargo", "test", "--offline", "--locked", "--manifest-path", repo / "rust/game-api/Cargo.toml",
                    *tests), check=True, env=environment)
    evidence = dict(source_commit=revision, source_owner_sha256=digests, fixtures_sha256=sha256(path.read_bytes()).hexdigest(),
                    synthetic_transitions=synthetic_count, retained_transitions=len(cases)-synthetic_count,
                    retained_command_source=archive_source, retained_event_trace=observed_events,
                    retained_manual_passes=verified_submissions,
                    retained_priority_windows=verified_windows,
                    verified="Rust priority transition owner",
                    live_game_execution_verified=False)
    (output / "priority-pass-receipt.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))
