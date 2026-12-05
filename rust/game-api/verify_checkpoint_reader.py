"""Compare the standalone Rust checkpoint reader with retained Game Records."""

import argparse
import ast
from hashlib import sha256
import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Any

from verify_record_save import source_at


def python_reader(repo, revision):
    sources = {
        "quorune/record.py": {"_read_jsonl", "_read_record_checkpoint"},
        "quorune/record_checkpoint.py": {"_normalize_checkpoint_payload"},
        "quorune/record_trust.py": {"_canonical_hash"},
    }
    namespace = dict(Any=Any, Path=Path, json=json, hashlib=hashlib)
    checksums = {}

    def load(path, names):
        source = source_at(repo, revision, path)
        functions = [node for node in ast.parse(source).body
                     if isinstance(node, ast.FunctionDef) and node.name in names]
        if {node.name for node in functions} != names:
            raise ValueError(f"The pinned checkpoint owner changed in {path}")
        exec(compile(ast.Module(body=functions, type_ignores=[]), path, "exec"), namespace)
        checksums[path] = sha256(source).hexdigest()

    def stable_json_bytes(value):
        return namespace["_python_stable_json"](value).encode("utf-8")

    for path, names in sources.items():
        load(path, names)
    if "stable_json_bytes" in namespace["_canonical_hash"].__code__.co_names:
        load("quorune/util.py", {"_python_stable_json"})
        namespace["stable_json_bytes"] = stable_json_bytes

    def state_hash(state):
        payload = dict(state)
        namespace["_normalize_checkpoint_payload"](payload)
        return namespace["_canonical_hash"](payload)

    namespace["authoritative_state_hash"] = state_hash
    return namespace["_read_record_checkpoint"], state_hash, checksums


def archive_receipt(directory, load, state_hash):
    manifest_bytes = (directory / "manifest.json").read_bytes()
    checkpoint_bytes = (directory / "checkpoint.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    checkpoint = load(directory)
    if (manifest["game_id"] != checkpoint["state"]["game_id"]
            or manifest["final_state_hash"] != checkpoint["state_hash"]
            or state_hash(checkpoint["state"]) != checkpoint["state_hash"]):
        raise ValueError("The retained checkpoint does not match its pinned manifest")
    ledger = directory / "opportunities.jsonl"
    exterior = "opportunity_journal_rows" in checkpoint
    return {
        "path": str(directory), "game_id": manifest["game_id"], "revision": checkpoint["state"]["revision"],
        "state_hash": checkpoint["state_hash"], "manifest_sha256": sha256(manifest_bytes).hexdigest(),
        "checkpoint_sha256": sha256(checkpoint_bytes).hexdigest(),
        "opportunity_rows": len(checkpoint["state"].get("action_opportunities", [])),
        "opportunity_journal_sha256": sha256(ledger.read_bytes()).hexdigest() if exterior and ledger.is_file() else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", action="append", type=Path, required=True)
    parser.add_argument("--cargo", default="cargo")
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(("git", "-C", repo, "rev-parse", f"{args.revision}^{{commit}}")).decode().strip()
    reader, state_hash, checksums = python_reader(repo, revision)
    archives = [archive_receipt(path.resolve(strict=True), reader, state_hash) for path in args.archive]
    fixture = output / "checkpoint-archive-fixtures.json"
    fixture.write_text(json.dumps(archives, indent=2) + "\n", encoding="utf-8")
    subprocess.run((args.cargo, "test", "--offline", "--locked", "--manifest-path",
                    repo / "rust/game-api/Cargo.toml", "--test", "record_state"), check=True,
                   env={**os.environ, "NULL_PRIORITY_CHECKPOINT_ARCHIVES": str(fixture)})
    receipt = {"source_commit": revision, "reference_source_sha256": checksums,
               "fixture_sha256": sha256(fixture.read_bytes()).hexdigest(),
               "archived_checkpoint_count": len(archives),
               "externally_stored_opportunities": sum(archive["opportunity_rows"] for archive in archives
                                                      if archive["opportunity_journal_sha256"] is not None),
               "verified": "Rust reconstruction and authoritative hashes for retained checkpoints",
               "live_game_execution_verified": False}
    (output / "checkpoint-reader-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))
