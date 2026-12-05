"""Generate priority decision and grant fixtures from the pinned Python owner."""

import argparse
import ast
from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

from browser_auth_contract import build_fixture, check_queries
from verify_record_save import source_at


def reference(repo, revision):
    declarations = {
        "quorune/model.py": {"DecisionGroup", "Capability"},
        "quorune/permissions.py": {"AuthorizedCommand", "CapabilityManager", "decision_context_for_capability", "PermissionDenied"},
    }
    counter = iter(range(1, 1000))
    namespace = dict(
        dataclass=dataclass, field=field, asdict=asdict,
        current_turn_controller=lambda state, actor: state.fixture_controller if actor == "A" else None,
        pending_library_search_control=lambda *_: None,
        secrets=SimpleNamespace(token_urlsafe=lambda width: f"fixture-{width}-{next(counter)}"),
    )
    digests = {}
    for path, names in declarations.items():
        source = source_at(repo, revision, path)
        tree = ast.parse(source)
        future = [node for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == "__future__"]
        owners = [node for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names]
        if {node.name for node in owners} != names:
            raise ValueError(f"Unable to extract the pinned priority owner from {path}")
        exec(compile(ast.Module(body=[*future, *owners], type_ignores=[]), path, "exec"), namespace)
        digests[path] = sha256(source).hexdigest()
    return namespace, digests


def fixtures(contract):
    for controlling_seat, empty_legal in [(None, False), ("B", False), (None, True), ("B", True)]:
        state = SimpleNamespace(pending_decision=None, ref_counters={"decision": 20}, revision=87,
                                capabilities={}, players={"A": SimpleNamespace(seat="A", in_game=True)},
                                fixture_controller=controlling_seat)
        manager = contract["CapabilityManager"](state)
        offers = [] if empty_legal else [{"id": "action-pass", "action": "pass"},
                                         {"id": "action-concede", "action": "concede"},
                                         {"id": "action-activate", "action": "activate"}]
        payload = {"stack": [], "legal": {"actions": offers}, "yield_modes": ["none"]}
        allowed = ["pass", "concede", "activate"]
        decision = manager.issue(kind="priority", role="pilot", actors=["A"], allowed_actions=allowed,
                                 payload_by_actor={"A": payload})
        original = decision.to_dict()
        expected = {}
        for grant in manager.pending_capabilities():
            context = contract["decision_context_for_capability"](decision, grant)
            actions = (context.get("legal") or {}).get("actions") or context.get("legal_actions") or [
                {"id": action, "action": action} for action in grant.allowed_actions
            ]
            expected[grant.principal] = [item["id"] for item in actions if item["action"] in grant.allowed_actions]
        responder = manager.capability_for(f"pilot:{controlling_seat or 'A'}")
        response = {"yield": "none"}
        manager.record_response(contract["AuthorizedCommand"](responder, decision, "pass", response))
        completed = manager.close_decision().to_dict()
        yield {
            "controller": controlling_seat, "counter": 20, "revision": 87, "allowed_actions": allowed,
            "payload": payload, "decision": original, "grants": expected,
            "responder": responder.principal, "response_id": "pass" if empty_legal else "action-pass",
            "response": response, "completed": completed,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--write-auth-queries", action="store_true")
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(("git", "-C", repo, "rev-parse", f"{args.revision}^{{commit}}")).decode().strip()
    contract, digests = reference(repo, revision)
    auth_digests = check_queries(repo, revision, write=args.write_auth_queries)
    auth_fixture = build_fixture(repo, output)
    examples = list(fixtures(contract))
    fixture = output / "decision-fixtures.json"
    fixture.write_text(json.dumps(examples, indent=2) + "\n", encoding="utf-8")
    subprocess.run(("cargo", "test", "--offline", "--locked", "--manifest-path", repo / "rust/game-api/Cargo.toml",
                    "--test", "priority_execution"), check=True,
                   env={**os.environ, "NULL_PRIORITY_DECISION_FIXTURES": str(fixture),
                        "NULL_PRIORITY_BROWSER_AUTH_FIXTURE": str(auth_fixture)})
    evidence = dict(source_commit=revision, source_owner_sha256=digests,
                    fixtures_sha256=sha256(fixture.read_bytes()).hexdigest(), fixture_count=len(examples),
                    browser_auth_source_sha256=auth_digests,
                    browser_auth_fixture_sha256=sha256(auth_fixture.read_bytes()).hexdigest(),
                    browser_auth_database_sha256=sha256((output / "synthetic-command-auth.sqlite3").read_bytes()).hexdigest(),
                    native_http_owner_sha256=sha256((repo / "rust/game-api/src/priority_authority.rs").read_bytes()).hexdigest(),
                    authenticated_http_owner_verified=True, unsupported_final_pass_left_record_intact=True,
                    final_pass_begins_combat_with_fixture_rules_verified=True,
                    verified="browser-authenticated priority decision and scoped capability handoff", live_game_execution_verified=False)
    (output / "priority-decisions-receipt.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))
