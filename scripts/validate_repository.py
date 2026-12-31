from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
root_text = str(ROOT)
if root_text not in sys.path:
    sys.path.insert(0, root_text)

from scripts.tooling_io import read_json as _read_json, run_git as _run_git
from scripts.validate_python_runtime import validate as validate_python_runtime

FORBIDDEN_TRACKED = (
    re.compile(r"^(?:run|runs|local|scratch|tmp)/", re.IGNORECASE),
    re.compile(r"^data/(?:bulk|cache|downloads)/", re.IGNORECASE),
    re.compile(r"^data/.*\.sqlite3(?:-.+)?$", re.IGNORECASE),
    re.compile(r"^(?:build|dist)/", re.IGNORECASE),
    re.compile(r"(?:^|/)\.arena\.lock$", re.IGNORECASE),
    re.compile(r"\.(?:whl|pem|key)$", re.IGNORECASE),
)
# Prefixes are part of each expression, so an absent prefix proves that
# branch cannot match. A newly added ordinary regex still runs unconditionally.
_PREFIXES: dict[re.Pattern[bytes], tuple[bytes, ...]] = {}


def _prefixed(*branches: tuple[bytes, bytes]) -> re.Pattern[bytes]:
    rule = re.compile(b"|".join(re.escape(prefix) + b"(?:" + suffix + b")" for prefix, suffix in branches))
    _PREFIXES[rule] = tuple(prefix for prefix, _ in branches)
    return rule


SECRET_PATTERNS = {
    "GitHub token": _prefixed(
        (b"gh", rb"[pousr]_[A-Za-z0-9_]{10,}"),
        (b"github_pat_", rb"[A-Za-z0-9_]{10,}"),
    ),
    "OpenAI-style key": _prefixed((b"sk-", rb"[A-Za-z0-9_-]{20,}")),
    "AWS access key": _prefixed((b"AKIA", rb"[0-9A-Z]{16}")),
    "private key": _prefixed((b"-----BEGIN ", rb"(?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    "raw capability": _prefixed(
        (b'"c_', rb'[A-Za-z0-9_-]{8,}["\x27]'),
        (b"'c_", rb'[A-Za-z0-9_-]{8,}["\x27]'),
    ),
}


def _secret_labels(data: bytes):
    for label, rule in SECRET_PATTERNS.items():
        prefixes = _PREFIXES.get(rule)
        if prefixes is not None and not any(prefix in data for prefix in prefixes):
            continue
        if rule.search(data):
            yield label


MAX_SOURCE_BLOB_BYTES = 10 * 1024 * 1024


def _git(*args: str) -> str:
    return _run_git(ROOT, *args, text=True)


def validate_schemas() -> int:
    try:
        from jsonschema.validators import validator_for
    except ImportError as exc:
        raise RuntimeError(
            "Install requirements-dev.txt before schema validation"
        ) from exc
    checked = 0
    paths = [
        *(ROOT / "schemas").glob("*.json"),
        *(ROOT / "quorune" / "schemas").glob("*.json"),
    ]
    for path in sorted(paths):
        schema = _read_json(path)
        validator_for(schema).check_schema(schema)
        checked += 1
    return checked


def validate_public_fixture() -> None:
    path = ROOT / "tests" / "fixtures" / "sanitized-replay-smoke.json"
    fixture = _read_json(path)
    required = {"schema_version", "fixture_kind", "seed", "profile", "decks", "actions"}
    missing = sorted(required - set(fixture))
    if missing:
        raise ValueError(f"{path} is missing {missing}")
    serialized = path.read_bytes()
    for label in _secret_labels(serialized):
        raise ValueError(f"{path} contains {label}")


def validate_tracked_files(*, scan_history: bool = True) -> tuple[int, int]:
    history_revision = _git("rev-parse", "--verify", "HEAD").strip() if scan_history else None
    tracked = [os.fsdecode(name) for name in _run_git(ROOT, "ls-files", "-z").split(b"\0") if name]
    errors: list[str] = []
    scanned_bytes = 0
    for relative in tracked:
        normalized = relative.replace("\\", "/")
        if any(pattern.search(normalized) for pattern in FORBIDDEN_TRACKED):
            errors.append(f"forbidden tracked artifact: {normalized}")
            continue
        path = ROOT / relative
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            continue
        except (IsADirectoryError, PermissionError):
            if not path.is_dir():
                raise
            continue
        scanned_bytes += len(data)
        if len(data) > MAX_SOURCE_BLOB_BYTES:
            errors.append(f"tracked file exceeds 10 MiB: {normalized}")
        for label in _secret_labels(data):
            errors.append(f"{normalized} contains {label}")
    if scan_history and history_revision is not None:
        historical_paths = {
            line.replace("\\", "/")
            for line in _git(
                "log", history_revision, "--name-only", "--pretty=format:"
            ).splitlines()
            if line
        }
        for relative in sorted(historical_paths):
            if any(pattern.search(relative) for pattern in FORBIDDEN_TRACKED):
                errors.append(f"forbidden artifact remains in history: {relative}")
        objects = _git("rev-list", "--objects", history_revision).splitlines()
        if objects:
            batch = subprocess.run(
                [
                    "git",
                    "cat-file",
                    "--batch-check=%(objecttype) %(objectname) %(objectsize)",
                ],
                cwd=ROOT,
                input="\n".join(line.split(" ", 1)[0] for line in objects) + "\n",
                text=True,
                encoding="utf-8",
                stdout=subprocess.PIPE,
                check=True,
            ).stdout.splitlines()
            paths_by_oid = {
                line.split(" ", 1)[0]: (
                    line.split(" ", 1)[1] if " " in line else ""
                )
                for line in objects
            }
            for line in batch:
                kind, object_id, size = line.split(" ", 2)
                if kind == "blob" and int(size) > MAX_SOURCE_BLOB_BYTES:
                    errors.append(
                        "historical blob exceeds 10 MiB: "
                        f"{paths_by_oid.get(object_id, object_id)}"
                    )
    if errors:
        raise ValueError("\n".join(sorted(set(errors))))
    return len(tracked), scanned_bytes


def validate_generated_platform_status() -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "update_platform_status.py"),
            "--check",
        ],
        cwd=ROOT,
        check=True,
    )


def validate_generated_architecture_audit() -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "update_architecture_audit.py"),
            "--check",
        ],
        cwd=ROOT,
        check=True,
    )


def validate_generated_protocol_reference() -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "update_protocol_reference.py"),
            "--check",
        ],
        cwd=ROOT,
        check=True,
    )


def validate_generated_rules_queue() -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "update_rules_scheduler.py"),
            "--check",
        ],
        cwd=ROOT,
        check=True,
    )


def validate_architecture_policy() -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "validate_architecture.py"),
            "--check",
        ],
        cwd=ROOT,
        check=True,
    )


def validate_documentation_policy() -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "validate_documentation.py"),
            "--check",
        ],
        cwd=ROOT,
        check=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--fast-push",
        action="store_true",
        help="Fast pre-push safety check over tracked files without full history blob scan.",
    )
    mode.add_argument('--tracked-only', action='store_true',
        help='Check tracked files and HEAD ancestry before expensive generated checks')
    mode.add_argument(
        "--source-contracts", action="store_true",
        help="Check schemas, the public replay fixture, and tracked ancestry after generated verification.",
    )
    args = parser.parse_args()
    result = {"ok": True, "python_runtime": validate_python_runtime(ROOT)}
    if not (args.tracked_only or args.fast_push):
        result["schemas_checked"] = validate_schemas()
        validate_public_fixture()
        result["public_replay_fixture"] = "pass"
    if not (args.tracked_only or args.source_contracts or args.fast_push):
        validate_generated_platform_status()
        validate_generated_architecture_audit()
        validate_generated_protocol_reference()
        validate_generated_rules_queue()
        validate_architecture_policy()
        validate_documentation_policy()
        result.update({
            "platform_status_stale_check": "pass",
            "architecture_audit_stale_check": "pass",
            "protocol_reference_stale_check": "pass",
            "rules_queue_stale_check": "pass",
            "architecture_policy": "pass",
            "documentation_policy": "pass",
        })
    tracked, scanned_bytes = validate_tracked_files(scan_history=not args.fast_push)
    result.update({
        "tracked_files_checked": tracked,
        "tracked_bytes_scanned": scanned_bytes,
        "secret_and_capability_scan": "pass",
        "history_artifact_scan": "skipped-fast-push" if args.fast_push else "pass",
    })
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"repository validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
