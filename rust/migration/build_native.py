"""Build and pin the native extension without replacing a loaded binary."""
import argparse
from hashlib import file_digest, sha256
from itertools import count
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile

MODULE_NAME = "_quorune_rules_native"
SHA256_RE = re.compile(r"[0-9a-f]{64}")
GIT_SHA_RE = re.compile(r"[0-9a-f]{40}")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def json_digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def command_output(args, *, cwd=None):
    return subprocess.check_output(args, text=True, cwd=cwd)


def git_head(repo):
    return command_output(("git", "-C", str(repo), "rev-parse", "HEAD")).strip()


def native_library_names():
    if sys.platform == "win32":
        return f"{MODULE_NAME}.dll", ".pyd"
    if sys.platform == "darwin":
        return f"lib{MODULE_NAME}.dylib", ".so"
    return f"lib{MODULE_NAME}.so", ".so"


def source_digests(repo, crate):
    inputs = [p for p in sorted((crate / "src").rglob("*")) if p.is_file()]
    inputs.extend([crate / "Cargo.toml", crate / "Cargo.lock"])
    for path in (crate / "build.rs", repo / "rust-toolchain.toml", repo / "rust-toolchain",
                 repo / ".cargo/config", repo / ".cargo/config.toml"):
        if path.exists():
            inputs.append(path)
    if any(p.resolve(strict=True) != p or not p.is_file() for p in inputs):
        raise ValueError("Unexpected redirected native input")
    return {path.relative_to(repo).as_posix(): digest(path) for path in inputs}


def native_target(output, build_input_sha256):
    # Keep enough path space for the Windows linker's object and PDB names.
    for slot in count():
        target = output / f"t{slot}"
        marker = target / "native-build-input"
        try:
            target.mkdir(parents=True)
        except FileExistsError:
            if marker.is_file() and marker.read_text(encoding="ascii") == build_input_sha256:
                return target
        else:
            marker.write_text(build_input_sha256, encoding="ascii")
            return target


def release_environment(repo, cargo, profile_sha256):
    """The independently pinned profile also covers linker, SDK and registry inputs."""
    if not SHA256_RE.fullmatch(profile_sha256):
        raise ValueError("A reviewed native profile SHA256 is required")
    rustc = shutil.which("rustc")
    if not rustc:
        raise FileNotFoundError("rustc")
    versions = {}
    for program, args in ((cargo, ["--version", "--verbose"]), (rustc, ["-vV"])):
        versions[Path(program).name] = {
            "report": command_output([program, *args], cwd=repo),
            "binary": digest(Path(program).resolve()),
        }
    flags = {k: v for k, v in os.environ.items()
             if k.startswith(("CARGO_", "RUST", "PYO3_", "CC_", "CXX_"))
             or k in {"CC", "CXX", "CL", "LINK", "PATH", "LIB", "INCLUDE", "LIBPATH"}}
    return {
        "profile": profile_sha256, "versions": versions, "platform": sys.platform,
        "python_binary": digest(Path(sys.executable).resolve()),
        "environment_sha256": json_digest(flags),
    }


def reuse_native(output, origin, expected, inputs, files, commit, *, features=()):
    """Bind a separate consumer receipt. Never relabel or overwrite the original build."""
    data = origin.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError("Native build receipt changed")
    record = json.loads(data)
    binary = record["binary_sha256"]
    if not SHA256_RE.fullmatch(binary):
        raise ValueError("Invalid native module checksum")
    directory = output / "modules" / binary
    _, suffix = native_library_names()
    library = directory / (MODULE_NAME + suffix)
    identity = json_digest(record)
    if (origin != directory / f"receipt-{identity}.json" or origin.resolve() != origin
            or library.resolve() != library or record["library"] != str(library)
            or record["module_directory"] != str(directory)
            or not GIT_SHA_RE.fullmatch(record["source_commit"])
            or record["build_input_sha256"] != inputs or record["source_sha256"] != files
            or record.get("features", []) != list(features)
            or digest(library) != binary):
        raise ValueError("Native provenance mismatch. Build the reviewed inputs afresh")
    receipt = {
        "kind": "verified-native-consumer", "consumer_commit": commit,
        "source_commit": record["source_commit"], "source_sha256": files,
        "build_input_sha256": inputs, "binary_sha256": binary,
        "receipt_path": str(origin), "receipt_sha256": expected,
        "module_directory": str(directory), "library": str(library),
    }
    if features:
        receipt["features"] = list(features)
    path = directory / f"consumer-{commit}-{expected}.json"
    if not path.exists():
        with path.open("x", encoding="utf-8") as out:
            json.dump(receipt, out, indent=2)
    if json.loads(path.read_bytes()) != receipt:
        raise ValueError("Changed consumer receipt")
    return {**receipt, "consumer_receipt_path": str(path)}


def native_build(repo, output, offline, *, profile_sha256=None, reuse=None, receipt_sha256=None, native_game=False):
    crate = repo / "rust/rules-runtime"
    cargo = shutil.which("cargo")
    if cargo is None:
        raise FileNotFoundError("Cargo is required to build the native rules extension")
    source_commit = git_head(repo)
    cargo_version = command_output((cargo, "--version")).strip()
    files = source_digests(repo, crate)
    build_inputs = {
        "sources": files,
        "cargo": cargo_version,
        "python_executable": str(Path(sys.executable).resolve()),
        "python_version": sys.version,
    }
    features = ("python", "native-game") if native_game else ()
    if features:
        build_inputs["features"] = list(features)
    if profile_sha256:
        build_inputs["release_environment"] = release_environment(repo, cargo, profile_sha256)
    if bool(reuse) != bool(receipt_sha256) or (reuse and not profile_sha256):
        raise ValueError("Reuse requires an origin, receipt hash and reviewed native profile")
    build_input_sha256 = json_digest(build_inputs)
    if reuse:
        consumed = reuse_native(
            output, reuse.absolute(), receipt_sha256, build_input_sha256, files, source_commit,
            features=features,
        )
        if (source_digests(repo, crate) != files
                or git_head(repo) != source_commit
                or release_environment(repo, cargo, profile_sha256) != build_inputs["release_environment"]):
            raise ValueError("Native inputs changed during verification")
        return consumed
    # Distinct crate inputs can have older mtimes in another Git worktree.
    target = native_target(output, build_input_sha256)
    manifest = crate / "Cargo.toml"
    command = [cargo, "build", "--release", "--locked", "--manifest-path", str(manifest), "--target-dir", str(target)]
    if offline:
        command.append("--offline")
    if features:
        command.extend(("--lib", "--no-default-features", "--features", ",".join(features)))
    subprocess.run(command, cwd=repo, check=True, env={**os.environ, "PYO3_PYTHON": sys.executable})
    library, suffix = native_library_names()
    binary = (target / "release" / library).read_bytes()
    if (source_digests(repo, crate) != files
            or git_head(repo) != source_commit):
        raise ValueError("Native sources or their Git head changed during the build")
    sha = sha256(binary).hexdigest()
    version = output / "modules" / sha
    version.mkdir(parents=True, exist_ok=True)
    installed = version / (MODULE_NAME + suffix)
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
    if features:
        receipt["features"] = list(features)
    if profile_sha256:
        if release_environment(repo, cargo, profile_sha256) != build_inputs["release_environment"]:
            raise ValueError("Native profile changed during build")
        receipt["release_environment"] = build_inputs["release_environment"]
    identity = json_digest(receipt)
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
    parser.add_argument("--native-game", action="store_true", help="Build the opt-in native gameplay Python adapter")
    parser.add_argument("--profile-sha256", help="Reviewed release toolchain/profile digest")
    parser.add_argument("--reuse", type=Path, help="Exact verified builder receipt")
    parser.add_argument("--receipt-sha256", help="Independent digest of the builder receipt")
    args = parser.parse_args()
    repo = args.repo.resolve()
    output = (args.output or (repo / "local/native-rules")).resolve()
    print(json.dumps(native_build(
        repo, output, args.offline, profile_sha256=args.profile_sha256,
        reuse=args.reuse, receipt_sha256=args.receipt_sha256, native_game=args.native_game,
    ), indent=2))
