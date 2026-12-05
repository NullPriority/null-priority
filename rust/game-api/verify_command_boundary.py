"""Verify the standalone command intake against the pinned Python contract."""

import argparse
import ast
import copy
from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import re
import math
from random import Random
import struct
import subprocess
from types import SimpleNamespace
from typing import Mapping


def python_contract(repo, revision):
    revision = subprocess.check_output(("git", "-C", repo, "rev-parse", f"{revision}^{{commit}}")).decode().strip()
    original = subprocess.check_output(("git", "-C", repo, "show", f"{revision}:quorune/service.py"))
    tree = ast.parse(original)
    keep = [
        node for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "__future__"
        or isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "COMMAND_ID_RE"
                                              for target in node.targets)
        or isinstance(node, ast.ClassDef) and node.name in {
            "CommandEnvelope", "CommandReceipt", "IdempotencyRecord", "GameService",
        }
    ]
    if len(keep) != 6:
        raise ValueError("The pinned command-envelope owner no longer matches the fixture extractor")
    methods = {"_receipt", "_envelope_error", "_command_availability_error", "_journal_receipts", "command"}
    service = next(node for node in keep if isinstance(node, ast.ClassDef) and node.name == "GameService")
    service.body = [node for node in service.body if isinstance(node, ast.FunctionDef) and node.name in methods]
    if {node.name for node in service.body} != methods:
        raise ValueError("The pinned command service no longer matches the fixture extractor")
    namespace = dict(re=re, copy=copy, dataclass=dataclass, Mapping=Mapping, _quorune_rules_native=None,
                     hashlib=hashlib, json=json, replace=replace, PROTOCOL_VERSION="3.0")
    exec(compile(ast.Module(body=keep, type_ignores=[]), "quorune/service.py", "exec"), namespace)
    return namespace, revision, hashlib.sha256(original).hexdigest()


def command_body():
    return dict(protocol_version="3.0", game_id="game-1", command_id="fixture-1",
                decision_id="decision-1", action_id="action-1", capability="synthetic-fixture-token",
                expected_view_revision=1, choices={})


def cases(decode):
    command = command_body()
    fixtures = [("ordinary", command), ("wrong_shape", [command])]
    random = Random(577)
    decimals = [struct.unpack(">d", random.getrandbits(64).to_bytes(8, "big"))[0] for _ in range(512)]
    choices = {"recorded": {"🃏": [0, -0.0, 1e20, 2**100, "quote\"\n\\"]},
               "float_matrix": [value for value in decimals if math.isfinite(value)]}
    fixtures.append(("canonical_fingerprint", {**command, "choices": choices}))
    for field, values in {
        "expected_view_revision": (-1, 2**100, 1.0, True, "1"),
        "command_id": ("", "x_1:2", "_x", "é", "a"*129, 12, True, False, 1.5, 1e-7, 1e20, 0.0),
        "choices": ([], {"$serde_json::private::Number": "123", "wide": 2**100}),
        "game_id": ("", 2),
        "protocol_version": (False, "99.1"),
    }.items():
        fixtures.extend((f"{field}-{index}", {**command, field: value}) for index, value in enumerate(values))
    fixtures.extend(("missing-"+field, {key: value for key, value in command.items() if key != field})
                    for field in ("action_id", "decision_id", "choices", "expected_view_revision"))
    fixtures.append(("spoofed_identity", {**command, "principal": "pilot:other", "actor": "another"}))
    for name, value in fixtures:
        body = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        outcome = {"name": name, "body": body}
        try:
            envelope = decode(value)
        except (ValueError, TypeError) as error:
            detail = "Command envelope must be an object" if type(value) is not dict else str(error)
            yield {**outcome, "error": detail}
        else:
            yield {**outcome, "command_id": envelope.command_id, "revision": str(envelope.expected_view_revision),
                   "fingerprint": envelope.request_fingerprint()}


def admission_cases(contract):
    class ReachedChoices(Exception):
        pass

    def reached_choices(*_args, **_kwargs):
        raise ReachedChoices

    decode = contract["CommandEnvelope"].from_mapping
    receipt_type = contract["CommandReceipt"]
    reference = contract["GameService"]
    command = command_body()
    committed = receipt_type(True, "accepted", "Fixture committed", "game-1", "fixture-1",
                             "decision-1", 2, True, (4, 5))
    fingerprint = decode(command).request_fingerprint()
    default_view = dict(revision=1, status="in_progress", administrative_stop=False, player_in_game=True,
                        pending_decision_id="decision-1", capability=command["capability"],
                        legal_action_ids=["action-1", "action-2"])
    for name, body_changes, view_changes, prior, principal in [
        ("execute", {}, {}, False, "pilot:A"),
        ("execute_second_action", {"action_id": "action-2"}, {}, False, "pilot:A"),
        ("newly_created", {}, {"status": "created"}, False, "pilot:A"),
        ("protocol_precedes_other_validation", {"protocol_version": "4.0", "game_id": "other"}, {}, False, "pilot:A"),
        ("wrong_game", {"game_id": "other"}, {}, False, "pilot:A"),
        ("replay_at_new_revision_after_pause", {"capability": "changed-token"}, {"status": "paused", "revision": 2}, True, "pilot:A"),
        ("same_id_changed_request", {"choices": {"choice": "different"}}, {}, True, "pilot:A"),
        ("idempotency_separated_by_seat", {}, {}, True, "pilot:B"),
        ("game_paused", {}, {"status": "paused"}, False, "pilot:A"),
        ("administratively_stopped", {}, {"status": "paused", "administrative_stop": True}, False, "pilot:A"),
        ("game_finished", {}, {"status": "finished"}, False, "pilot:A"),
        ("player_left", {}, {"player_in_game": False}, False, "pilot:A"),
        ("missing_decision", {}, {"pending_decision_id": None}, False, "pilot:A"),
        ("stale_decision", {"decision_id": "old"}, {"revision": 2}, False, "pilot:A"),
        ("stale_view", {"expected_view_revision": -1}, {"capability": None}, False, "pilot:A"),
        ("stale_view_wide", {"expected_view_revision": 2**80}, {}, False, "pilot:A"),
        ("missing_capability", {}, {"capability": None}, False, "pilot:A"),
        ("wrong_capability", {"capability": "changed-token"}, {}, False, "pilot:A"),
        ("action_not_offered", {"action_id": "unissued"}, {}, False, "pilot:A"),
    ]:
        view = {**default_view, **view_changes}
        request = {**command, **body_changes}
        service = reference.__new__(reference)
        decision_id = view["pending_decision_id"]
        decision = SimpleNamespace(decision_id=decision_id, payload_by_actor={}) if decision_id else None
        capability = SimpleNamespace(token=view["capability"], actor=None) if view["capability"] else None
        service.session = SimpleNamespace(
            record_status=view["status"],
            pause_reason={"kind": "administrative_stop"} if view["administrative_stop"] else None,
            state=SimpleNamespace(game_id="game-1", revision=view["revision"], pending_decision=decision,
                                  players={principal.removeprefix("pilot:"): SimpleNamespace(in_game=view["player_in_game"])}),
            engine=SimpleNamespace(permissions=SimpleNamespace(capability_for=lambda _principal: capability)),
        )
        stored = SimpleNamespace(receipt=committed, request_fingerprint=fingerprint)
        service.idempotency = SimpleNamespace(
            get=lambda game, seat, command_id: stored if prior and (game, seat, command_id) ==
            ("game-1", "pilot:A", "fixture-1") else None)
        service._selected_action = lambda _principal, action: ({}, "priority") if action in view["legal_action_ids"] else (None, None)
        service._choice_error = reached_choices
        contract["GameService"].command.__globals__["mana_pool_choice_context"] = lambda _state, _actor, _kind, context: context
        fixture = dict(name=name, body=json.dumps(request), view=view, principal=principal)
        if prior:
            fixture["committed"] = {"fingerprint": fingerprint, "receipt": committed.to_dict()}
        try:
            response = service.command(decode(request), principal=principal, commit_idempotency=False)
        except ReachedChoices:
            yield {**fixture, "execute": view["legal_action_ids"].index(request["action_id"])}
        else:
            yield {**fixture, "receipt": response.to_dict()}


def runtime_dependencies(cargo, manifest, target):
    metadata = json.loads(subprocess.check_output((
        cargo, "metadata", "--offline", "--locked", "--format-version", "1",
        "--filter-platform", target, "--manifest-path", manifest,
    )))
    resolve = metadata["resolve"]
    packages = {package["id"]: package for package in metadata["packages"]}
    nodes = {node["id"]: node for node in resolve["nodes"]}
    pending = [resolve["root"]]
    visited = set()
    while pending:
        package = pending.pop()
        if package in visited:
            continue
        visited.add(package)
        pending.extend(dependency["pkg"] for dependency in nodes[package]["deps"]
                       if any(kind["kind"] is None for kind in dependency["dep_kinds"]))
        if any("python" in name for name in nodes[package]["features"]):
            raise ValueError(f"The Rust command intake enables Python in {packages[package]['name']}")
    names = sorted(packages[package]["name"] for package in visited)
    if any(name.startswith(("pyo3", "python", "cpython")) for name in names):
        raise ValueError("The command intake links a Python runtime dependency")
    return names


def journal_snapshot(contract, path):
    source = path.read_bytes()
    owner = contract["GameService"].__new__(contract["GameService"])
    owner.session = SimpleNamespace(commands=(json.loads(line) for line in source.splitlines() if line.strip()))
    records = {}
    for principal, command_id, record in owner._journal_receipts():
        value = (principal, command_id, record.request_fingerprint, record.receipt.to_dict())
        key = (principal, command_id)
        if records.setdefault(key, value) != value:
            raise ValueError(f"Conflicting committed command receipts in {path.name}")
    game_ids = {row[3]["game_id"] for row in records.values()}
    if len(game_ids) != 1:
        raise ValueError(f"Expected receipts for one game in {path.name}")
    wire = json.dumps([records[key] for key in sorted(records)], ensure_ascii=False,
                      allow_nan=False, separators=(",", ":")).encode()
    return {"journal": str(path), "journal_sha256": hashlib.sha256(source).hexdigest(),
            "game_id": next(iter(game_ids)), "receipt_count": len(records),
            "receipt_index_sha256": hashlib.sha256(wire).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cargo", default="cargo")
    parser.add_argument("--target", default=os.environ.get("CARGO_BUILD_TARGET"))
    parser.add_argument("--archive-commands", action="append", type=Path, default=[],
                        help="Compare the native receipt index with a retained Game Record v3 command journal")
    args = parser.parse_args()
    repo = args.repo.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    contract, revision, owner_digest = python_contract(repo, args.revision)
    examples = list(cases(contract["CommandEnvelope"].from_mapping))
    fixture = output / "command-fixtures.json"
    fixture.write_text(json.dumps(examples, indent=2) + "\n", encoding="utf-8")
    admissions = list(admission_cases(contract))
    admission_fixture = output / "admission-fixtures.json"
    admission_fixture.write_text(json.dumps(admissions, indent=2) + "\n", encoding="utf-8")
    archives = [journal_snapshot(contract, path.resolve(strict=True)) for path in args.archive_commands]
    archive_fixtures = output / "journal-receipt-fixtures.json"
    archive_fixtures.write_text(json.dumps(archives, indent=2) + "\n", encoding="utf-8")
    manifest = repo / "rust/game-api/Cargo.toml"
    target = args.target or next(line.removeprefix("host: ") for line in
                                 subprocess.check_output(("rustc", "-vV"), text=True).splitlines()
                                 if line.startswith("host: "))
    dependencies = runtime_dependencies(args.cargo, manifest, target)
    subprocess.run((args.cargo, "test", "--offline", "--locked", "--manifest-path", manifest, "--target", target), check=True,
                   env={**os.environ, "NULL_PRIORITY_COMMAND_FIXTURES": str(fixture),
                        "NULL_PRIORITY_ADMISSION_FIXTURES": str(admission_fixture),
                        "NULL_PRIORITY_JOURNAL_RECEIPT_FIXTURES": str(archive_fixtures)})
    report = {"source_commit": revision, "pinned_python_command_owner_sha256": owner_digest,
              "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(), "fixture_count": len(examples),
              "admission_fixtures_sha256": hashlib.sha256(admission_fixture.read_bytes()).hexdigest(),
              "admission_fixture_count": len(admissions),
              "journal_receipt_fixtures_sha256": hashlib.sha256(archive_fixtures.read_bytes()).hexdigest(),
              "archived_journal_count": len(archives),
              "archived_receipt_count": sum(archive["receipt_count"] for archive in archives),
              "target": target,
              "rust_only_normal_dependencies": dependencies,
              "verified": "native command intake, request fingerprints, ordered admission, receipt recovery, and HTTP round trip with a Rust fixture authority",
              "live_game_execution_verified": False}
    (output / "command-boundary-receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
