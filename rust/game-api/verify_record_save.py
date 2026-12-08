"""Verify Rust recovery from an interrupted, pinned Python record writer."""

import argparse
import ast
from contextlib import contextmanager, nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import subprocess
import sys


CRATE = Path(__file__).resolve().parent
GAME_ID = "game-001"
INTERRUPTED = 23
BEFORE = "a" * 64
AFTER = "b" * 64


def source_at(repo, revision, path):
    return subprocess.check_output(("git", "-C", repo, "show", f"{revision}:{path}"))


def load_transaction(source, checkpoint):
    names = {"_SAVE_RECOVERY_DIRECTORY", "_JOURNAL_RECOVERY_SIZES", "_TERMINAL_REVIEW_PENDING",
             "_REPLACED_RECORD_FILES", "_IN_PLACE_RECORD_FILES", "_SAVED_RECORD_FILES"}
    functions = {"_retain_replaced_file", "_restore_interrupted_record", "_record_save_transaction"}
    body = [node for node in ast.parse(source).body
            if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in names for target in node.targets)
            or isinstance(node, ast.FunctionDef) and node.name in functions]
    journal = next(node for node in ast.parse(checkpoint).body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "RECORD_JOURNALS" for target in node.targets))
    if len(body) != len(names) + len(functions):
        raise ValueError("The pinned Game Record transaction layout changed")
    namespace = dict(Path=Path, os=os, json=json, copyfile=copyfile, TemporaryDirectory=TemporaryDirectory,
                     contextmanager=contextmanager, recoverable_journal_appends=lambda _: nullcontext())
    exec(compile(ast.Module(body=[journal, *body], type_ignores=[]), "quorune/persistence.py", "exec"), namespace)
    return namespace["_record_save_transaction"]


def manifest(hash_value):
    return json.dumps({"schema_version": 3, "game_id": GAME_ID, "final_state_hash": hash_value}, sort_keys=True).encode()


def checkpoint_bytes(hash_value, revision):
    return json.dumps({"schema_version": 3, "state_hash": hash_value,
                       "state": {"game_id": GAME_ID, "revision": revision}}, sort_keys=True).encode()


def seed(directory):
    files = {"manifest.json": manifest(BEFORE), "checkpoint.json": checkpoint_bytes(BEFORE, 1),
             "commands.jsonl": b'{"sequence":1}\n', "events.jsonl": b'{"sequence":1}\n',
             "cursors.json": b'{"cursor":1}\n', "plans.json": b'{"plan":1}\n'}
    for name, value in files.items():
        (directory / name).write_bytes(value)
    return {name: sha256(value).hexdigest() for name, value in files.items()}


def interrupt(transaction, directory):
    with transaction(directory):
        for name in ("commands.jsonl", "events.jsonl"):
            with (directory / name).open("ab") as journal:
                journal.write(b'{"sequence":2}\n')
                journal.flush()
                os.fsync(journal.fileno())
        (directory / "opportunities.jsonl").write_bytes(b'{"sequence":2}\n')
        (directory / "cursors.json").write_bytes(b'{"cursor":2}\n')
        (directory / "plans.json").unlink()
        for name, value in (("checkpoint.json", checkpoint_bytes(AFTER, 2)), ("manifest.json", manifest(AFTER))):
            staged = directory / (name + ".fixture")
            staged.write_bytes(value)
            staged.replace(directory / name)
        os._exit(INTERRUPTED)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cargo", default="cargo")
    parser.add_argument("--interrupt-fixture", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    revision = subprocess.check_output(("git", "-C", repo, "rev-parse", f"{args.revision}^{{commit}}")).decode().strip()
    source = source_at(repo, revision, "quorune/persistence.py")
    checkpoint = source_at(repo, revision, "quorune/record_checkpoint.py")
    if args.interrupt_fixture:
        directory = args.interrupt_fixture.resolve(strict=True)
        if directory.name != GAME_ID or not directory.is_relative_to(output):
            raise ValueError("The interrupted-save fixture must be inside the test output directory")
        interrupt(load_transaction(source, checkpoint), directory)
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run((sys.executable, CRATE / "generate_record_layout.py", "--check"), check=True)
    with TemporaryDirectory(prefix="record-save-fixture-", dir=output) as temporary:
        root = Path(temporary).resolve()
        directory = root / GAME_ID
        directory.mkdir()
        original = seed(directory)
        child = subprocess.run((sys.executable, __file__, "--repo", repo, "--revision", revision,
                                "--output", output, "--interrupt-fixture", directory))
        if child.returncode != INTERRUPTED or not (directory / ".record-save-pending").is_dir():
            raise ValueError("The pinned Python writer did not leave a pending transaction")
        fixture = root / "expected-record.json"
        fixture.write_text(json.dumps({"root": str(root), "game_id": GAME_ID, "original_sha256": original,
                                       "removed": ["opportunities.jsonl"]}), encoding="utf-8")
        subprocess.run((args.cargo, "test", "--offline", "--locked", "--manifest-path", CRATE / "Cargo.toml",
                        "--test", "record_save"), check=True,
                       env={**os.environ, "NULL_PRIORITY_INTERRUPTED_RECORD_FIXTURE": str(fixture)})
    report = {"source_commit": revision, "python_persistence_sha256": sha256(source).hexdigest(),
              "python_checkpoint_sha256": sha256(checkpoint).hexdigest(),
              "restored_python_backup_files": len(original), "verified": "native commit, rollback, and recovery of a Python pending save",
              "live_game_execution_verified": False}
    (output / "record-save-receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
