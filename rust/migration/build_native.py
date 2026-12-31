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

MODULE_NAME = "_np_rules_native"
EXTENSION_LIB_NAME = "np_python_ext"
PACKAGE_NAME = "np-rules-native"
EXTENSION_PACKAGE_NAME = "np-python"
EXTENSION_CRATE_REL = "rust/python"
RUNTIME_CRATE_REL = "rust/rules-runtime"
LOWERING_PACKAGE_NAME = "np-lowering"
LOWERING_CRATE_REL = "rust/lowering"
BINARY_SPECS = {
    "np_native": (PACKAGE_NAME, RUNTIME_CRATE_REL),
    "np_project": (LOWERING_PACKAGE_NAME, LOWERING_CRATE_REL),
}
STANDALONE_FEATURE = "native-game"
STANDALONE_BINARIES = ("np_native", "np_project")
STANDALONE_FEATURES = ("native-game", "native-profile")
RECEIPT_SCHEMA_VERSION = 1
SHA256_RE = re.compile(r"[0-9a-f]{64}")
GIT_SHA_RE = re.compile(r"[0-9a-f]{40}")
PYTHON_ENV_PREFIXES = ("PYO3_", "PYTHON")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def json_digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def command_output(args, *, cwd=None):
    return subprocess.check_output(args, text=True, cwd=cwd)


def git_head(repo):
    return command_output(("git", "-C", str(repo), "rev-parse", "HEAD")).strip()


def git_tree(repo):
    return command_output(("git", "-C", str(repo), "rev-parse", "HEAD^{tree}")).strip()


def host_target_triple(repo):
    rustc = shutil.which("rustc")
    if not rustc:
        raise FileNotFoundError("rustc is required to detect target triple")
    for line in command_output((rustc, "-vV"), cwd=repo).splitlines():
        if line.startswith("host: "):
            return line.split("host: ", 1)[1].strip()
    raise ValueError("could not determine rustc host target triple")


def standalone_binary_name(name):
    return f"{name}.exe" if sys.platform == "win32" else name


def cargo_build_env(*, python_executable=None, standalone=False):
    env = dict(os.environ)
    env["CARGO_INCREMENTAL"] = os.environ.get("CARGO_INCREMENTAL", "0") if not standalone else "0"
    if standalone:
        for key in list(env):
            if key.startswith(PYTHON_ENV_PREFIXES):
                env.pop(key, None)
    elif python_executable is not None:
        env["PYO3_PYTHON"] = python_executable
    return env


def native_library_names():
    if sys.platform == "win32":
        return f"{EXTENSION_LIB_NAME}.dll", ".pyd"
    if sys.platform == "darwin":
        return f"lib{EXTENSION_LIB_NAME}.dylib", ".so"
    return f"lib{EXTENSION_LIB_NAME}.so", ".so"


def source_digests(repo, crate):
    inputs = [p for p in sorted((crate / "src").rglob("*")) if p.is_file()]
    inputs.extend([crate / "Cargo.toml", repo / "Cargo.toml", repo / "Cargo.lock"])
    for path in (crate / "build.rs", repo / "rust-toolchain.toml", repo / "rust-toolchain",
                 repo / ".cargo/config", repo / ".cargo/config.toml"):
        if path.exists():
            inputs.append(path)
    if any(p.resolve(strict=True) != p or not p.is_file() for p in inputs):
        raise ValueError("Unexpected redirected native input")
    return {path.relative_to(repo).as_posix(): digest(path) for path in inputs}


def native_target(output, build_input_sha256, *, respect_env=True):
    if respect_env:
        configured = os.environ.get("CARGO_TARGET_DIR", "").strip()
        if configured:
            target = Path(configured).expanduser().resolve()
            target.mkdir(parents=True, exist_ok=True)
            return target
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
    crate = repo / EXTENSION_CRATE_REL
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
    features = ("native-game",) if native_game else ()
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
    subprocess.run(command, cwd=repo, check=True, env=cargo_build_env(python_executable=sys.executable))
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


def _install_artifact(destination, payload, expected_sha):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        with NamedTemporaryFile(dir=destination.parent, suffix=".new", delete=False) as staged:
            staged.write(payload)
            temporary = Path(staged.name)
        try:
            if not destination.exists():
                os.replace(temporary, destination)
        except PermissionError:
            if not destination.exists() or digest(destination) != expected_sha:
                raise
        finally:
            temporary.unlink(missing_ok=True)
    if digest(destination) != expected_sha:
        raise ValueError(f"Installed artifact differs from its build checksum: {destination}")


def standalone_build(
    repo,
    output,
    *,
    bins=STANDALONE_BINARIES,
    offline=True,
    feature=STANDALONE_FEATURE,
    release=True,
    target_triple=None,
    profile_sha256=None,
):
    """Build CPython-free standalone Rust binaries (np_native / np_project)."""
    selected_bins = tuple(dict.fromkeys(bins))
    if not selected_bins or any(name not in STANDALONE_BINARIES for name in selected_bins):
        raise ValueError(f"bins must be a nonempty subset of {STANDALONE_BINARIES}")
    if feature not in STANDALONE_FEATURES:
        raise ValueError(f"standalone feature must be one of {STANDALONE_FEATURES}")
    if "np_project" in selected_bins and feature != STANDALONE_FEATURE:
        raise ValueError("np_project must be built with --features native-game")

    runtime_crate = repo / RUNTIME_CRATE_REL
    selected_crates = tuple(dict.fromkeys(repo / BINARY_SPECS[name][1] for name in selected_bins))
    cargo = shutil.which("cargo")
    if cargo is None:
        raise FileNotFoundError("Cargo is required to build standalone native binaries")
    source_commit = git_head(repo)
    source_tree = git_tree(repo)
    resolved_triple = target_triple or host_target_triple(repo)
    cargo_version = command_output((cargo, "--version")).strip()
    files = {}
    for input_crate in dict.fromkeys((runtime_crate, *selected_crates)):
        files.update(source_digests(repo, input_crate))
    build_inputs = {
        "sources": files,
        "cargo": cargo_version,
        "bins": list(selected_bins),
        "features": [feature],
        "default_features": False,
        "target_triple": resolved_triple,
        "release": bool(release),
        "offline": bool(offline),
        "cargo_incremental": "0",
        "cpython_free": True,
    }
    if profile_sha256:
        build_inputs["release_environment"] = release_environment(repo, cargo, profile_sha256)
    build_input_sha256 = json_digest(build_inputs)
    target = native_target(output, build_input_sha256, respect_env=True)
    lockfile = repo / "Cargo.lock"
    env = cargo_build_env(standalone=True)
    for bin_name in selected_bins:
        manifest = repo / BINARY_SPECS[bin_name][1] / "Cargo.toml"
        command = [
            cargo, "build",
            *(("--release",) if release else ()),
            *(("--offline",) if offline else ()),
            "--locked",
            "--no-default-features",
            "--features", feature,
            "--manifest-path", str(manifest),
            "--target-dir", str(target),
        ]
        if target_triple:
            command.extend(("--target", target_triple))
        command.extend(("--bin", bin_name))
        subprocess.run(command, cwd=repo, check=True, env=env)
    after_files = {}
    for input_crate in dict.fromkeys((runtime_crate, *selected_crates)):
        after_files.update(source_digests(repo, input_crate))
    if after_files != files or git_head(repo) != source_commit:
        raise ValueError("Native sources or their Git head changed during the standalone build")

    profile_dir = "release" if release else "debug"
    built_root = (target / target_triple / profile_dir) if target_triple else (target / profile_dir)
    lock_sha = digest(lockfile)
    binaries_report = {}
    for bin_name in selected_bins:
        manifest_sha = digest(repo / BINARY_SPECS[bin_name][1] / "Cargo.toml")
        exe_name = standalone_binary_name(bin_name)
        built_path = built_root / exe_name
        payload = built_path.read_bytes()
        sha = sha256(payload).hexdigest()
        installed = output / "bins" / sha / exe_name
        _install_artifact(installed, payload, sha)
        per_bin_receipt = {
            "schema_version": RECEIPT_SCHEMA_VERSION,
            "kind": "native-game-build",
            "source": {"commit": source_commit, "tree": source_tree},
            "package": BINARY_SPECS[bin_name][0],
            "target": bin_name,
            "target_triple": resolved_triple,
            "features": [feature],
            "default_features": False,
            "offline": bool(offline),
            "locked": True,
            "cpython_free": True,
            "cargo_incremental": "0",
            "cargo_target_dir": str(target),
            "cargo": cargo_version,
            "manifest_sha256": manifest_sha,
            "lock_sha256": lock_sha,
            "binary_sha256": sha,
            "binary": str(installed),
            "build_input_sha256": build_input_sha256,
        }
        if profile_sha256:
            per_bin_receipt["release_environment"] = build_inputs["release_environment"]
        receipt_id = json_digest(per_bin_receipt)
        receipt_path = installed.parent / f"build-receipt-{bin_name}-{receipt_id}.json"
        if not receipt_path.exists():
            receipt_path.write_text(json.dumps(per_bin_receipt, indent=2), encoding="utf-8")
        per_bin_receipt["receipt_path"] = str(receipt_path)
        binaries_report[bin_name] = per_bin_receipt

    if len(selected_bins) == 1:
        return binaries_report[selected_bins[0]]
    bundle = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "kind": "standalone-native-bundle",
        "source": {"commit": source_commit, "tree": source_tree},
        "target_triple": resolved_triple,
        "features": [feature],
        "default_features": False,
        "offline": bool(offline),
        "locked": True,
        "cpython_free": True,
        "cargo_incremental": "0",
        "cargo_target_dir": str(target),
        "build_input_sha256": build_input_sha256,
        "binaries": binaries_report,
    }
    bundle_id = json_digest(bundle)
    bundle_path = output / "bins" / f"standalone-bundle-{bundle_id}.json"
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    if not bundle_path.exists():
        bundle_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    bundle["receipt_path"] = str(bundle_path)
    return bundle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--allow-online", action="store_true", help="Permit online Cargo resolution for standalone builds")
    parser.add_argument("--native-game", action="store_true", help="Build the opt-in native gameplay Python adapter")
    parser.add_argument("--standalone", action="store_true",
                        help="Build standalone CPython-free np_native and np_project (--no-default-features --features native-game --offline --locked)")
    parser.add_argument("--bin", dest="bins", action="append", choices=STANDALONE_BINARIES,
                        help="Build one or more standalone CPython-free binaries (implies --standalone)")
    parser.add_argument("--feature", choices=STANDALONE_FEATURES, default=STANDALONE_FEATURE,
                        help="Root Cargo feature for standalone builds (default: native-game)")
    parser.add_argument("--target-triple", help="Optional explicit Rust target triple for standalone builds")
    parser.add_argument("--debug", action="store_true", help="Build standalone binaries in debug profile instead of release")
    parser.add_argument("--profile-sha256", help="Reviewed release toolchain/profile digest")
    parser.add_argument("--reuse", type=Path, help="Exact verified builder receipt")
    parser.add_argument("--receipt-sha256", help="Independent digest of the builder receipt")
    args = parser.parse_args()
    repo = args.repo.resolve()
    output = (args.output or (repo / "local/native-rules")).resolve()
    if args.standalone or args.bins:
        if args.native_game or args.reuse or args.receipt_sha256:
            parser.error("--standalone/--bin cannot be combined with --native-game or --reuse")
        selected = args.bins or list(STANDALONE_BINARIES)
        print(json.dumps(standalone_build(
            repo,
            output,
            bins=selected,
            offline=not args.allow_online,
            feature=args.feature,
            release=not args.debug,
            target_triple=args.target_triple,
            profile_sha256=args.profile_sha256,
        ), indent=2))
    else:
        print(json.dumps(native_build(
            repo, output, args.offline, profile_sha256=args.profile_sha256,
            reuse=args.reuse, receipt_sha256=args.receipt_sha256, native_game=args.native_game,
        ), indent=2))
