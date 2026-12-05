"""Build and pin the native extension without replacing a loaded binary."""
import argparse
from hashlib import sha256
from itertools import count
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def source_digests(repo, crate):
    inputs = [*sorted((crate / "src").rglob("*.rs")), crate / "Cargo.toml", crate / "Cargo.lock"]
    return {path.relative_to(repo).as_posix(): digest(path) for path in inputs}


def native_target(output, build_input_sha256):
    # Keep enough path space for the Windows linker's object and PDB names.
    for attempt in count():
        identity = build_input_sha256 if attempt == 0 else sha256(
            f"{build_input_sha256}:{attempt}".encode("ascii"),
        ).hexdigest()
        target = output / f"t{identity[:12]}"
        marker = target / "native-build-input"
        try:
            target.mkdir(parents=True)
        except FileExistsError:
            if marker.is_file() and marker.read_text(encoding="ascii") == build_input_sha256:
                return target
        else:
            marker.write_text(build_input_sha256, encoding="ascii")
            return target


def native_build(repo, output, offline):
    crate = repo / "rust/rules-runtime"
    cargo = shutil.which("cargo")
    if cargo is None:
        raise FileNotFoundError("Cargo is required to build the native rules extension")
    head_command = ("git", "-C", str(repo), "rev-parse", "HEAD")
    source_commit = subprocess.check_output(head_command, text=True).strip()
    cargo_version = subprocess.check_output((cargo, "--version"), text=True).strip()
    files = source_digests(repo, crate)
    build_inputs = {
        "sources": files,
        "cargo": cargo_version,
        "python_executable": str(Path(sys.executable).resolve()),
        "python_version": sys.version,
    }
    build_input_sha256 = sha256(json.dumps(build_inputs, sort_keys=True).encode("utf-8")).hexdigest()
    # Distinct crate inputs can have older mtimes in another Git worktree.
    target = native_target(output, build_input_sha256)
    manifest = crate / "Cargo.toml"
    command = [cargo, "build", "--release", "--locked", "--manifest-path", str(manifest), "--target-dir", str(target)]
    if offline:
        command.append("--offline")
    subprocess.run(command, cwd=repo, check=True, env={**os.environ, "PYO3_PYTHON": sys.executable})
    if sys.platform == "win32":
        library, suffix = "_quorune_rules_native.dll", ".pyd"
    elif sys.platform == "darwin":
        library, suffix = "lib_quorune_rules_native.dylib", ".so"
    else:
        library, suffix = "lib_quorune_rules_native.so", ".so"
    binary = (target / "release" / library).read_bytes()
    if (source_digests(repo, crate) != files
            or subprocess.check_output(head_command, text=True).strip() != source_commit):
        raise ValueError("Native sources or their Git head changed during the build")
    sha = sha256(binary).hexdigest()
    version = output / "modules" / sha
    version.mkdir(parents=True, exist_ok=True)
    installed = version / ("_quorune_rules_native" + suffix)
    if not installed.exists():
        with NamedTemporaryFile(dir=version, suffix=".new", delete=False) as staged:
            staged.write(binary)
            temporary = Path(staged.name)
        try:
            if not installed.exists():
                os.replace(temporary, installed)
        except PermissionError:
            if not installed.exists() or digest(installed) != sha:
                raise
        finally:
            temporary.unlink(missing_ok=True)
    if digest(installed) != sha:
        raise ValueError("The native module differs from its build checksum")
    receipt = {
        "source_commit": source_commit,
        "build_input_sha256": build_input_sha256,
        "library": str(installed),
        "module_directory": str(version),
        "binary_sha256": sha,
        "cargo": cargo_version,
        "python": sys.version,
        "source_sha256": files,
    }
    identity = sha256(json.dumps(receipt, sort_keys=True).encode("utf-8")).hexdigest()
    path = version / f"receipt-{identity}.json"
    if not path.exists():
        path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    receipt["receipt_path"] = str(path)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    repo = args.repo.resolve()
    output = (args.output or (repo / "local/native-rules")).resolve()
    print(json.dumps(native_build(repo, output, args.offline), indent=2))
