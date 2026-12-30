"""Inspect and smoke-test an existing no-CPython native game executable.

The verifier does not build Rust. It verifies a frozen source and binary build
receipt, inspects the selected Cargo graph and imports, then invokes the
public runner interface with reduced process environment. A sanitized process
environment does not imply an operating system without CPython installed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


SCHEMA_VERSION = 1
MANIFEST = "rust/rules-runtime/Cargo.toml"
LOCKFILE = "rust/rules-runtime/Cargo.lock"
PACKAGE = "quorune-rules-native"
BINARY = "np_native"
PROFILE_FEATURE = "native-game"
GIT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
PYTHON_PACKAGE = re.compile(r"^(?:pyo3|cpython|rustpython|pythonize)(?:$|-)|^python3-dll-a$")
PYTHON_LIBRARY = re.compile(r"(?i)^(?:lib)?(?:python(?:\d|[.-])|pypy(?:\d|[.-]))")
PE_LIBRARY = re.compile(r"(?im)^\s*([A-Z0-9_+.-]+\.dll)\s*$")
ELF_LIBRARY = re.compile(r"(?m)\(NEEDED\).*?\[([^]]+)\]")
COFF_LIBRARY = re.compile(r"(?im)^\s*Name:\s*([A-Z0-9_+.-]+\.dll)\s*$")


def run(args, *, cwd: Path, env=None, input_text: str | None = None, codes=(0,)):
    result = subprocess.run(
        [str(arg) for arg in args],
        cwd=cwd,
        env=env,
        input=input_text,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=55,
        check=False,
    )
    if result.returncode not in codes:
        detail = result.stderr.strip().splitlines()[:5]
        raise ValueError(f"{Path(args[0]).name} exited {result.returncode}: {' | '.join(detail)}")
    return result


def git_text(repo: Path, *args: str) -> str:
    return run(["git", *args], cwd=repo).stdout.strip()


def frozen_source(repo: Path, expected_commit: str) -> dict[str, str]:
    current = git_text(repo, "rev-parse", "HEAD")
    if (
        GIT_ID.fullmatch(expected_commit) is None
        or current != expected_commit
        or git_text(repo, "status", "--porcelain")
    ):
        raise ValueError("Verification requires a clean checkout at the full candidate commit")
    return {"commit": current, "tree": git_text(repo, "rev-parse", "HEAD^{tree}")}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_bytes())


def git_source_hash(repo: Path, source: dict, path: str) -> str:
    data = subprocess.check_output(
        ["git", "show", f"{source['commit']}:{path}"], cwd=repo, timeout=30,
    )
    return sha256_bytes(data)


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def selected_graph(repo: Path, target: str) -> dict:
    base = ["--offline", "--locked", "--manifest-path", MANIFEST]
    graph = run(
        [
            "cargo", "tree", *base, "--target", target, "--no-default-features",
            "--features", PROFILE_FEATURE, "-e", "normal,build", "--prefix", "none",
            "--format", "{p} [{f}]",
        ],
        cwd=repo,
    ).stdout
    roots = [
        line for line in graph.splitlines() if line.startswith(f"{PACKAGE} ")
    ]
    if roots == []:
        raise ValueError("The native Cargo graph did not contain the expected root package")
    feature_fields = {line.rsplit("[", 1)[-1].split("]", 1)[0] for line in roots}
    if len(feature_fields) != 1:
        raise ValueError("The native Cargo graph resolved conflicting root feature sets")
    features = sorted(set(next(iter(feature_fields)).split(",")) - {""})
    packages = sorted({line.split()[0] for line in graph.splitlines() if line.strip()})
    python_packages = [package for package in packages if PYTHON_PACKAGE.search(package)]
    if features != [PROFILE_FEATURE] or python_packages:
        raise ValueError(
            f"The strict executable requires only the native-game root feature and no Python package"
            f" (features {features!r}, Python packages {python_packages!r})"
        )
    metadata = json.loads(run(
        ["cargo", "metadata", *base, "--no-deps", "--format-version", "1"], cwd=repo,
    ).stdout)
    targets = [
        target_row
        for package in metadata["packages"] if package["name"] == PACKAGE
        for target_row in package["targets"]
        if target_row["name"] == BINARY and target_row["kind"] == ["bin"]
    ]
    if len(targets) != 1 or targets[0].get("required-features") != [PROFILE_FEATURE]:
        raise ValueError("The standalone runner must be gated by native-game in Cargo metadata")
    return {
        "target_triple": target,
        "binary_target": BINARY,
        "cargo_version": run(["cargo", "--version"], cwd=repo).stdout.strip(),
        "root_features": features,
        "default_features": False,
        "package_names": packages,
        "python_packages": python_packages,
        "tree_sha256": sha256_bytes(graph.encode("utf-8")),
    }


def inspector(binary: Path, executable: Path | None):
    with binary.open("rb") as stream:
        header = stream.read(4)
    if header[:2] == b"MZ":
        candidates = ("llvm-readobj", "dumpbin")
    elif header == b"\x7fELF":
        candidates = ("readelf", "llvm-readelf")
    elif header in {b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"}:
        candidates = ("otool",)
    else:
        raise ValueError("Expected a platform-native PE, ELF, or Mach-O executable")
    if executable:
        executable = executable.resolve(strict=True)
        if executable.stem.casefold() not in candidates:
            raise ValueError(f"Executable inspector must be one of {', '.join(candidates)}")
        return executable, executable.stem.casefold()
    for name in candidates:
        found = shutil.which(name)
        if found:
            return Path(found), name
    raise ValueError(
        f"Expose a binary import inspector ({', '.join(candidates)}) or supply --link-tool"
    )


def linkage(binary: Path, executable: Path | None, cwd: Path) -> dict:
    tool, name = inspector(binary, executable)
    if name == "llvm-readobj":
        output = run([tool, "--coff-imports", binary], cwd=cwd).stdout
        if "Format: COFF" not in output:
            raise ValueError("COFF inspector did not identify a valid PE image")
        libraries = COFF_LIBRARY.findall(output)
    elif name == "dumpbin":
        output = run([tool, "/nologo", "/dependents", binary], cwd=cwd).stdout
        if "File Type: EXECUTABLE IMAGE" not in output:
            raise ValueError("Dumpbin did not identify a valid executable image")
        libraries = PE_LIBRARY.findall(output)
    elif name in {"readelf", "llvm-readelf"}:
        output = run([tool, "--dynamic", binary], cwd=cwd).stdout
        if "Dynamic section" not in output and "There is no dynamic section" not in output:
            raise ValueError("ELF inspector did not identify a valid dynamic section")
        libraries = ELF_LIBRARY.findall(output)
    else:
        output = run([tool, "-L", binary], cwd=cwd).stdout
        if ":" not in output.partition("\n")[0]:
            raise ValueError("Mach-O inspector did not identify a valid load command")
        libraries = [line.strip().split(" (", 1)[0] for line in output.splitlines()[1:] if line.strip()]
    libraries = sorted(set(libraries), key=str.casefold)
    python_libraries = [library for library in libraries if PYTHON_LIBRARY.search(re.split(r"[/\\]", library)[-1])]
    if python_libraries:
        raise ValueError(f"The executable imports Python runtime libraries: {python_libraries!r}")
    return {
        "inspector": name,
        "direct_imports": libraries,
        "python_libraries": python_libraries,
        "scope": "direct executable imports",
        "inspector_output_sha256": sha256_bytes(output.encode("utf-8")),
    }


def verify_build(repo: Path, source: dict, target: str, binary: Path, receipt_path: Path) -> dict:
    raw = receipt_path.read_bytes()
    build = json.loads(raw)
    expected = {
        "schema_version": SCHEMA_VERSION,
        "kind": "native-game-build",
        "source": source,
        "package": PACKAGE,
        "target": BINARY,
        "target_triple": target,
        "features": [PROFILE_FEATURE],
        "default_features": False,
        "manifest_sha256": git_source_hash(repo, source, MANIFEST),
        "lock_sha256": git_source_hash(repo, source, LOCKFILE),
        "binary_sha256": file_hash(binary),
    }
    different = [key for key, value in expected.items() if key not in build or build[key] != value]
    if different:
        raise ValueError(f"Build receipt does not match the source, features, and executable: {different!r}")
    return {"receipt_sha256": sha256_bytes(raw), "binary_sha256": expected["binary_sha256"]}


def isolated_environment(scratch: Path) -> dict[str, str]:
    environment = {
        "HOME": str(scratch),
        "USERPROFILE": str(scratch),
        "TEMP": str(scratch),
        "TMP": str(scratch),
        "TMPDIR": str(scratch),
        "PATH": "",
    }
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot")
        if not system_root:
            raise ValueError("Windows system runtime requires SystemRoot")
        environment["SystemRoot"] = system_root
        environment["PATH"] = str(Path(system_root) / "System32")
    return environment


def case_setup(pack: Path, format_name: str, decks: list[str], seed: int):
    seats = {"duel": 2, "pod": 4}
    if format_name not in seats or len(decks) != seats[format_name]:
        raise ValueError("Use exactly two named decks for duel or four for pod")
    setup = ["--artifact", pack, "--format", format_name, "--seed", str(seed), "--first", "0"]
    for deck in decks:
        setup.extend(["--deck", deck])
    return setup


def session(binary: Path, setup: list, principal: str, requests: list[dict], scratch: Path) -> list[dict]:
    arguments = [binary, "session", *setup, "--principal", principal]
    data = "".join(json.dumps(request, separators=(",", ":")) + "\n" for request in requests)
    result = run(arguments, cwd=scratch, env=isolated_environment(scratch), input_text=data)
    replies = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if len(replies) != len(requests) or replies[-1] != {"status": "bye"}:
        raise ValueError("Unexpected strict-session JSONL response cardinality or close")
    return replies


def strict_replay(binary: Path, pack: Path, setup: list, commands: Path, scratch: Path, resume: Path | None):
    replay_setup = ["--artifact", pack, "--resume", resume] if resume else setup
    expected = read_json(commands)
    if not isinstance(expected, list) or not expected:
        raise ValueError("Replay witness requires a nonempty array of typed native commands")
    expected_revision = expected[-1]["expected_revision"] + 1
    environment = isolated_environment(scratch)
    replay = run(
        [binary, "play", *replay_setup, "--commands", commands],
        cwd=scratch,
        env=environment,
        codes=(0, 3),
    )
    report = json.loads(replay.stdout)
    (attempt,) = report["attempts"]
    if (
        attempt["accepted"] != len(expected)
        or attempt["revision"] != expected_revision
        or attempt["events"] <= 0
    ):
        raise ValueError("The supplied witness did not commit every command with game events")
    outcome = attempt["outcome"]["status"]
    exit_by_outcome = {"win": 0, "draw": 0, "input_exhausted": 3}
    if exit_by_outcome.get(outcome) != replay.returncode:
        raise ValueError(f"Unexpected strict replay outcome: {outcome}")

    checkpoint = scratch / "receipt-checkpoint.json"
    saved = run(
        [binary, "checkpoint", *replay_setup, "--commands", commands, "--output", checkpoint],
        cwd=scratch,
        env=environment,
    )
    status = json.loads(saved.stdout)
    if status != {"status": "saved", "accepted": len(expected), "revision": expected_revision}:
        raise ValueError("Checkpoint did not commit the same native witness")
    restored = session(
        binary, ["--artifact", pack, "--resume", checkpoint],
        "spectator", [{"op": "observe"}, {"op": "quit"}], scratch,
    )[0]
    if (
        restored["status"] != "observation"
        or restored["observation"]["state"]["rev"] != expected_revision
        or restored["observation"].get("decision") is not None
    ):
        raise ValueError("Reopened checkpoint did not preserve revision and spectator scope")

    corrupt = scratch / "corrupt-checkpoint.json"
    changed = read_json(checkpoint)
    changed["catalog_fingerprint"] = "0" * 64
    corrupt.write_text(json.dumps(changed), encoding="utf-8")
    denied = run(
        [binary, "session", "--artifact", pack, "--resume", corrupt, "--principal", "spectator"],
        cwd=scratch,
        env=environment,
        input_text='{"op":"observe"}\n{"op":"quit"}\n',
        codes=(2, 3),
    )
    if any(
        json.loads(line).get("status") == "observation"
        for line in denied.stdout.splitlines()
        if line.startswith("{")
    ):
        raise ValueError("Runner projected a game with a corrupt restore fingerprint")

    return {
        "commands_sha256": file_hash(commands),
        "starting_checkpoint_sha256": file_hash(resume) if resume else None,
        "accepted": attempt["accepted"],
        "events": attempt["events"],
        "revision": attempt["revision"],
        "outcome": outcome,
        "checkpoint_reopened": True,
        "corrupt_checkpoint_rejected": True,
    }


def strict_probe(
    binary: Path, pack: Path, format_name: str, decks: list[str], seed: int,
    scratch: Path, commands: Path | None, resume: Path | None,
):
    setup = case_setup(pack, format_name, decks, seed)
    observe = {"op": "observe"}
    quit_request = {"op": "quit"}
    initial = session(binary, setup, "0", [observe, quit_request], scratch)[0]
    observer = session(binary, setup, "spectator", [observe, quit_request], scratch)[0]
    if initial["status"] != "observation" or observer["status"] != "observation":
        raise ValueError("Strict runner did not return scoped opening observations")
    player_view = initial["observation"]
    spectator_view = observer["observation"]
    decision = player_view["decision"]
    if not decision or spectator_view.get("decision") is not None or player_view == spectator_view:
        raise ValueError("Opening decision is missing or escapes the player-only observation")
    private_hand = player_view["state"]["players"][decision["actor"]]["hand"]
    observer_players = spectator_view["state"]["players"]
    if not private_hand or any("hand" in row or "known_hand" in row for row in observer_players.values()):
        raise ValueError("Fresh opening hand visibility is not principal-scoped")
    (keep,) = [offer for offer in decision["legal_actions"] if offer["action"] == "keep"]
    revision = player_view["state"]["rev"]
    command = {
        "expected_revision": revision,
        "decision_id": int(decision["id"]),
        "offer_id": int(keep["id"]),
        "choices": {},
    }
    stale = {**command, "expected_revision": revision + 1}
    requests = [
        observe,
        {"op": "submit", "pilot": 1, "command": command},
        {"op": "submit", "pilot": 0, "command": stale},
        observe,
        {"op": "submit", "pilot": 0, "command": command},
        observe,
        quit_request,
    ]
    replies = session(binary, setup, "0", requests, scratch)
    if (
        replies[0] != initial or replies[3] != initial
        or replies[1] != {"status": "error", "code": "foreign_pilot"}
        or replies[2] != {"status": "error", "code": "stale_revision"}
        or replies[4] != {"status": "accepted", "revision": revision + 1}
        or replies[5]["status"] != "observation"
        or replies[5]["observation"]["state"]["rev"] != revision + 1
    ):
        raise ValueError("Strict runner failed a principal, revision, or valid opening action check")
    return {
        "result": "passed",
        "environment": "sanitized inherited environment",
        "format": format_name,
        "seed": seed,
        "pack_sha256": file_hash(pack),
        "opening_decision_scoped": True,
        "stale_command_rejected_without_view_change": True,
        "foreign_command_rejected_without_view_change": True,
        "accepted_opening_keep": True,
        "explicit_replay": strict_replay(binary, pack, setup, commands, scratch, resume)
        if commands else None,
    }


def inspect(args):
    repo = args.repo.resolve()
    source = frozen_source(repo, args.revision)
    graph = selected_graph(repo, args.target_triple)
    if args.mode == "graph":
        receipt = {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-graph",
            "result": "passed",
            "source": source,
            "selected_graph": graph,
        }
    else:
        binary = args.binary.resolve(strict=True)
        pack = args.pack.resolve(strict=True)
        build = verify_build(repo, source, args.target_triple, binary, args.build_receipt)
        import_evidence = linkage(binary, args.link_tool, repo)
        with tempfile.TemporaryDirectory(prefix="np-native-boundary-", dir=args.scratch) as directory:
            execution = strict_probe(
                binary, pack, args.format, args.deck, args.seed, Path(directory),
                args.commands.resolve(strict=True) if args.commands else None,
                args.resume.resolve(strict=True) if args.resume else None,
            )
        if file_hash(binary) != build["binary_sha256"] or file_hash(pack) != execution["pack_sha256"]:
            raise ValueError("Verified runner or card pack changed during strict execution")
        receipt = {
            "schema_version": SCHEMA_VERSION,
            "kind": "native-boundary",
            "result": "passed",
            "source": source,
            "binary_sha256": build["binary_sha256"],
            "build_receipt_sha256": build["receipt_sha256"],
            "selected_graph": graph,
            "linkage": import_evidence,
            "strict_execution": execution,
        }
    if frozen_source(repo, args.revision) != source:
        raise ValueError("Source changed during verification")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    graph = modes.add_parser("graph")
    boundary = modes.add_parser("boundary")
    for command in (graph, boundary):
        command.add_argument("--repo", type=Path, required=True)
        command.add_argument("--revision", required=True)
        command.add_argument("--target-triple", required=True)
        command.add_argument("--output", type=Path)
    boundary.add_argument("--binary", type=Path, required=True)
    boundary.add_argument("--link-tool", type=Path)
    boundary.add_argument("--build-receipt", type=Path, required=True)
    boundary.add_argument("--pack", type=Path, required=True)
    boundary.add_argument("--format", choices=["duel", "pod"], required=True)
    boundary.add_argument("--deck", action="append", required=True)
    boundary.add_argument("--seed", type=int, required=True)
    boundary.add_argument("--commands", type=Path)
    boundary.add_argument("--resume", type=Path, help="Initial trusted fixture for the scripted replay")
    boundary.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "boundary" and args.resume and not args.commands:
        boundary.error("--resume requires --commands")
    result = inspect(args)
    data = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as out:
            out.write(data)
    else:
        print(data, end="")


if __name__ == "__main__":
    main()
