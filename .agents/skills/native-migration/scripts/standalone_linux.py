"""Verify locked Linux build outputs and assemble a minimal standalone runtime root.

This tool uses the host standard library. It carries no source or networking
behavior into the resulting image. Docker loading and execution are separate
operator steps, and this tool never starts Docker or builds the product.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile


PACKAGE = "quorune-rules-native"
TARGET = "x86_64-unknown-linux-musl"
FEATURES = ["native-game"]
BINARY = "np_native"
BINARY_PATH = f"/app/{BINARY}"
PYTHON_DEPENDENCY = re.compile(r"(?i)^(?:pyo3|cpython|rustpython|pythonize|python3-dll-a)(?:-|$)")
TRACE_LIBRARY_NAMES = frozenset({
    "ld-musl-x86_64.so.1",
    "libc.musl-x86_64.so.1",
    "libdw.so.1",
    "libelf.so.1",
    "libz.so.1",
    "libfts.so.0",
    "libzstd.so.1",
    "liblzma.so.5",
    "libbz2.so.1",
})
PROCESS_SPAWN = {"fork", "vfork", "clone", "clone3"}
NETWORK_CALLS = {
    "socket", "socketpair", "connect", "bind", "listen", "accept", "accept4",
    "sendto", "sendmsg", "sendmmsg", "recvfrom", "recvmsg", "recvmmsg", "shutdown",
    "getsockname", "getpeername", "getsockopt", "setsockopt",
}


def sha(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def graph_evidence(path: Path) -> dict:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
    roots = [line for line in lines if line.startswith(f"{PACKAGE} ")]
    if not roots or any(not line.endswith("[native-game]") for line in roots):
        raise ValueError("Linux Cargo graph lacks the strict native-game root feature selection")
    package_rows = [
        re.match(r"^[│├└─\s]*([a-zA-Z0-9_-]+) v[0-9]", line)
        for line in lines if not line.strip("│├└─ ").startswith("[build-dependencies]")
    ]
    if any(not row for row in package_rows):
        raise ValueError("Unrecognized package row in the selected Cargo graph")
    names = sorted({row[1] for row in package_rows})
    python = [name for name in names if PYTHON_DEPENDENCY.search(name)]
    if python:
        raise ValueError(f"Selected Linux graph imports Python dependencies: {python!r}")
    return {
        "target_triple": TARGET,
        "root_features": FEATURES,
        "default_features": False,
        "package_names": names,
        "python_packages": python,
        "tree_sha256": sha(path),
    }


def build_target(path: Path) -> dict:
    messages = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    (finished,) = [entry for entry in messages if entry.get("reason") == "build-finished"]
    if finished.get("success") is not True:
        raise ValueError("Cargo did not report a successful build")
    (executable,) = [
        entry for entry in messages
        if entry.get("reason") == "compiler-artifact"
        and entry["target"]["name"] == BINARY
        and entry["target"]["kind"] == ["bin"]
        and entry.get("executable")
    ]
    declared_target = executable["target"]
    if (
        not executable["package_id"].startswith("path+file:///source/rust/rules-runtime#")
        or executable["features"] != FEATURES
        or declared_target.get("required-features") != FEATURES
        or declared_target["src_path"] != "/source/rust/rules-runtime/src/bin/np_native.rs"
        or executable["executable"] != f"/out/target/{TARGET}/release/{BINARY}"
        or executable["profile"]["test"]
    ):
        raise ValueError("Cargo did not produce the exact declared native release executable")
    return {
        "target": declared_target["name"],
        "argument_features": executable["features"],
        "build_messages_sha256": sha(path),
    }


def static_elf(binary: Path, output: Path) -> dict:
    header = binary.read_bytes()[:20]
    if (
        len(header) != 20 or header[:6] != b"\x7fELF\x02\x01"
        or int.from_bytes(header[18:20], "little") != 62
    ):
        raise ValueError("Candidate executable is not a Linux x86-64 ELF64 image")
    inspection = output.read_text(encoding="utf-8")
    if (
        "ELF64" not in inspection or "Advanced Micro Devices X86-64" not in inspection
        or re.search(r"\bINTERP\b|\(NEEDED\)", inspection)
    ):
        raise ValueError("Executable must have neither ELF interpreter nor shared-library imports")
    return {
        "format": "ELF64 x86-64",
        "interpreter": None,
        "direct_imports": [],
        "python_libraries": [],
        "readelf_sha256": sha(output),
    }


def build_evidence(stage: Path, build: Path):
    source_receipt = json.loads(stage.read_bytes())["source"]
    if source_receipt["staged_files_use_raw_git_blobs"] is not True:
        raise ValueError("Source stage has not verified raw tracked file contents")
    files = source_receipt["files"]
    source = {key: source_receipt[key] for key in ("commit", "tree")}
    binary = build / f"target/{TARGET}/release/{BINARY}"
    binary_sha256 = sha(binary)
    reported, claimed_path = (build / "binary.sha256").read_text(encoding="ascii").split()
    if reported != binary_sha256 or claimed_path != f"/out/target/{TARGET}/release/{BINARY}":
        raise ValueError("Output executable does not match build-time digest")
    return binary, {
        "source": source,
        "source_stage_receipt_sha256": sha(stage),
        "package": PACKAGE,
        "target": BINARY,
        "binary_sha256": binary_sha256,
        "manifest_sha256": files["rust/rules-runtime/Cargo.toml"],
        "lock_sha256": files["rust/rules-runtime/Cargo.lock"],
        "selected_graph": graph_evidence(build / "cargo-tree.txt"),
        "build_target": build_target(build / "cargo-build.jsonl"),
        "linkage": static_elf(binary, build / "elf.txt"),
    }


def tar_directory(archive: tarfile.TarFile, name: str):
    directory = tarfile.TarInfo(name)
    directory.type = tarfile.DIRTYPE
    directory.mode = 0o555
    archive.addfile(directory)


def runtime_root(output: Path, binary: Path, trace_tools: Path | None):
    files = {BINARY_PATH.removeprefix("/"): binary}
    directories = ["app", "fixtures", "out"]
    if trace_tools:
        libraries = trace_tools / "lib"
        known = {file.name for file in libraries.iterdir()} | {"ld-musl-x86_64.so.1"}
        if known != TRACE_LIBRARY_NAMES:
            raise ValueError("Unexpected members in the approved Alpine tracer library closure")
        directories.extend(["audit", "lib"])
        files["audit/strace"] = trace_tools / "strace"
        files["lib/ld-musl-x86_64.so.1"] = trace_tools / "ld-musl-x86_64.so.1"
        for name in sorted(known - {"ld-musl-x86_64.so.1"}):
            files[f"lib/{name}"] = libraries / name

    with tarfile.open(output, "x") as archive:
        for name in directories:
            tar_directory(archive, name)
        for name, file in sorted(files.items()):
            if file.is_symlink() or not file.is_file():
                raise ValueError(f"Runtime member must be an explicit ordinary file: {name}")
            data = file.read_bytes()
            member = tarfile.TarInfo(name)
            member.size = len(data)
            member.mode = 0o555 if name in {"app/np_native", "audit/strace", "lib/ld-musl-x86_64.so.1"} else 0o444
            archive.addfile(member, io.BytesIO(data))
    return {
        "sha256": sha(output),
        "files": {name: sha(file) for name, file in sorted(files.items())},
        "directories": sorted(directories),
        "contains_python_runtime": False,
    }


def trace_result(paths: list[Path]) -> dict:
    if not paths:
        raise ValueError("No traced runtime processes")
    launch = []
    prohibited = []
    for path in paths:
        for line in path.read_text(encoding="utf-8", errors="strict").splitlines():
            call = re.match(r"^([a-zA-Z0-9_]+)\(", line)
            if not call:
                continue
            name = call[1]
            if (
                name == "execve" and line.startswith(f'execve("{BINARY_PATH}",')
                and line.rstrip().endswith("= 0") and not launch
            ):
                launch.append(line)
            elif (
                name in {"execve", "execveat"}
                or name in NETWORK_CALLS
                or (name in PROCESS_SPAWN and "CLONE_THREAD" not in line)
            ):
                prohibited.append(f"{path.name}: {line}")
    if len(launch) != 1 or prohibited:
        raise ValueError(f"Invalid trace launch or possible host re-entry: {prohibited[:5]!r}")
    return {
        "runner_execs": len(launch),
        "trace_processes": len(paths),
        "attempted_rules_fallbacks": 0,
        "checks": ["exec", "non-thread process creation", "network"],
        "files": {path.name: sha(path) for path in sorted(paths)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    root = modes.add_parser("package")
    root.add_argument("--stage-receipt", type=Path, required=True)
    root.add_argument("--build-dir", type=Path, required=True)
    root.add_argument("--runtime-tar", type=Path, required=True)
    root.add_argument("--trace-tools", type=Path)
    root.add_argument("--output", type=Path)
    trace = modes.add_parser("trace")
    trace.add_argument("paths", nargs="+", type=Path)
    trace.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.mode == "package":
        binary, result = build_evidence(args.stage_receipt, args.build_dir)
        result["runtime_root"] = runtime_root(args.runtime_tar, binary, args.trace_tools)
    else:
        result = trace_result(args.paths)
    data = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            output.write(data)
    else:
        print(data, end="")


if __name__ == "__main__":
    main()
