"""Build and pin the native extension without replacing a loaded binary."""
import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
import re
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
import tomllib

MODULE_NAME = "_np_rules_native"
EXTENSION_LIB_NAME = "np_python_ext"
PACKAGE_NAME = "np-rules-native"
EXTENSION_PACKAGE_NAME = "np-python"
EXTENSION_CRATE_REL = "rust/python"
RUNTIME_CRATE_REL = "rust/rules-runtime"
CLI_PACKAGE_NAME = "np-native-cli"
CLI_CRATE_REL = "rust/native-cli"
LOWERING_PACKAGE_NAME = "np-lowering"
LOWERING_CRATE_REL = "rust/lowering"
BINARY_SPECS = {
    "np_native": (CLI_PACKAGE_NAME, CLI_CRATE_REL),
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
    # Let the selected workspace profile choose incremental compilation. Preserve
    # an explicit caller override, including CI's nonincremental configuration.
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


def checked_input(repo, path):
    path = Path(os.path.abspath(path))
    if not path.is_relative_to(repo) or path.resolve(strict=True) != path:
        raise ValueError(f"Unexpected redirected or external native input: {path}")
    return path


def local_crate_roots(repo, crate):
    """Conservative path-dependency closure, including inactive targets/features.

    Workspace inheritance uses the dependency's manifest key, so renamed crates
    work too. Build/dev dependencies and local patches are intentionally included:
    this receipt is valid for callers that select different Cargo targets.
    """
    repo = repo.resolve(strict=True)
    root = tomllib.loads((repo / "Cargo.toml").read_text(encoding="utf-8"))
    inherited = root.get("workspace", {}).get("dependencies", {})
    pending = [crate]
    for table in root.get("patch", {}).values():
        pending.extend(repo / spec["path"] for spec in table.values()
                       if isinstance(spec, dict) and "path" in spec)
    pending.extend(repo / spec["path"] for spec in root.get("replace", {}).values()
                   if isinstance(spec, dict) and "path" in spec)
    # Cargo's repository-local path overrides resolve relative to the directory
    # containing .cargo, just like its other relative configuration paths.
    for config in (repo / ".cargo/config", repo / ".cargo/config.toml"):
        if config.exists():
            settings = tomllib.loads(checked_input(repo, config).read_text(encoding="utf-8"))
            pending.extend(repo / path for path in settings.get("paths", []))
    seen = set()
    while pending:
        directory = checked_input(repo, pending.pop())
        if directory in seen:
            continue
        manifest = checked_input(repo, directory / "Cargo.toml")
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        seen.add(directory)
        tables = [data, *data.get("target", {}).values()]
        for table in tables:
            for kind in ("dependencies", "build-dependencies", "dev-dependencies"):
                for name, spec in table.get(kind, {}).items():
                    if not isinstance(spec, dict):
                        continue
                    base = directory
                    if spec.get("workspace"):
                        spec = inherited[name]
                        base = repo
                    if isinstance(spec, dict) and "path" in spec:
                        pending.append(base / spec["path"])
    return tuple(sorted(seen))


def source_paths(repo, crate, *, include_tests=False):
    """List the selected crate and every local dependency's source inputs."""
    repo = repo.resolve(strict=True)
    inputs = {repo / "Cargo.toml", repo / "Cargo.lock"}
    for directory in local_crate_roots(repo, crate):
        manifest = directory / "Cargo.toml"
        inputs.add(manifest)
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        for name in (("src", "tests", "benches", "examples") if include_tests else ("src",)):
            for path in (directory / name).rglob("*"):
                checked_input(repo, path)
                if path.is_file():
                    inputs.add(path)
        build = data.get("package", {}).get("build", "build.rs")
        if build is not False:
            path = directory / (build if isinstance(build, str) else "build.rs")
            if path.exists():
                inputs.add(path)
        targets = [data.get("lib", {}), *data.get("bin", [])]
        if include_tests:
            targets.extend(target for kind in ("test", "bench", "example") for target in data.get(kind, []))
        inputs.update(directory / target["path"] for target in targets if "path" in target)
    for path in (repo / "rust-toolchain.toml", repo / "rust-toolchain",
                 repo / ".cargo/config", repo / ".cargo/config.toml"):
        if path.exists():
            inputs.add(path)
    inputs = {checked_input(repo, path) for path in inputs}
    for path in inputs:
        if not path.is_file():
            raise ValueError(f"Native input is not a file: {path}")
    return tuple(sorted(inputs))


def source_digests(repo, crate):
    repo = repo.resolve(strict=True)
    return {path.relative_to(repo).as_posix(): digest(path) for path in source_paths(repo, crate)}


def native_target(output, cache_identity, *, respect_env=True):
    if respect_env:
        configured = os.environ.get("CARGO_TARGET_DIR", "").strip()
        if configured:
            target = Path(configured).expanduser().resolve()
            target.mkdir(parents=True, exist_ok=True)
            return target
    # The cache lane binds the worktree/toolchain/build selection, not source
    # contents. Cargo can reuse dependencies after an edit; immutable installed
    # binaries and their exact-input receipts continue to live under modules/bins.
    # Keep the path short for the Windows linker's object and PDB names.
    target = output / f"c{cache_identity[:16]}"
    target.mkdir(parents=True, exist_ok=True)
    marker = target / "native-build-lane"
    try:
        with marker.open("x", encoding="ascii") as stream:
            stream.write(cache_identity)
    except FileExistsError:
        if marker.read_text(encoding="ascii") != cache_identity:
            raise ValueError("Native Cargo cache lane identity mismatch")
    return target


@contextmanager
def locked_native_target(target):
    """Serialize helper clean/build/install transactions, including explicit targets."""
    with (target / "native-build.lock").open("a+b") as stream:
        try:
            if sys.platform == "win32":
                import msvcrt
                if stream.tell() == 0:
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ValueError("Another native helper is using this Cargo target; retry after it finishes") from error
        # Closing the file also releases the OS lock after an exception or exit.
        yield


def prepare_native_cache(repo, target, cache_identity, files, crates, cargo, env,
                         *, release=True, offline=True, target_triple=None):
    """Refresh only local packages when content changes defeat Cargo's mtime checks.

    A populated lane without a validated witness gets a one-time local refresh.
    Normal edits newer than the previous completed build retain Cargo's reuse.
    Old timestamps, deletions and inactive inputs are handled conservatively.
    Registry dependencies are never selected for cleaning.
    """
    # One current witness per target: switching worktree/selection in a caller
    # override must not resurrect a witness for artifacts another lane replaced.
    witness_path = target / "native-inputs-current.json"
    expected = {"schema_version": 1, "cache_identity": cache_identity,
                "target": str(target.resolve())}
    previous = None
    if witness_path.exists():
        previous = json.loads(witness_path.read_text(encoding="utf-8"))
        if (previous.get("schema_version") != 1
                or not isinstance(previous.get("cache_identity"), str)
                or not isinstance(previous.get("target"), str)
                or not isinstance(previous.get("sources"), dict)
                or not isinstance(previous.get("validated_at_ns"), int)):
            raise ValueError("Native cache input witness is invalid; use a fresh target directory")
        if any(previous.get(key) != value for key, value in expected.items()):
            previous = None
    # A failed/aborted build can modify some artifacts. Its old witness must not
    # survive and certify those artifacts after a later source rollback.
    witness_path.unlink(missing_ok=True)
    roots = set()
    for crate in crates:
        roots.update(local_crate_roots(repo, crate))
    packages = {
        root: tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8"))["package"]["name"]
        for root in roots
    }
    profile_dir = "release" if release else "debug"
    artifact_root = (target / target_triple / profile_dir) if target_triple else (target / profile_dir)
    refresh = set()
    if previous is None:
        if artifact_root.exists():
            refresh.update(roots)
    else:
        changed = {path for path in files.keys() | previous["sources"].keys()
                   if files.get(path) != previous["sources"].get(path)}
        for relative in changed:
            path = repo / relative
            # A smaller binary selection can stop covering a whole dependency.
            # Existing files leaving that selection are not source deletions.
            if relative not in files and path.exists():
                continue
            if relative in files and path.stat().st_mtime_ns > previous["validated_at_ns"]:
                continue
            owners = [root for root in roots if path.is_relative_to(root)]
            if owners:
                refresh.add(max(owners, key=lambda root: len(root.parts)))
            else:
                refresh.update(roots)
    if refresh:
        command = [cargo, "clean", "--locked", "--manifest-path", str(repo / "Cargo.toml"),
                   "--target-dir", str(target), "--profile", "release" if release else "dev"]
        if offline:
            command.append("--offline")
        if target_triple:
            command.extend(("--target", target_triple))
        for package in sorted({packages[root] for root in refresh}):
            command.extend(("--package", package))
        subprocess.run(command, cwd=repo, check=True, env=env)
    return witness_path, expected


def record_native_cache(witness, files):
    """Publish only after successful compilation and source/HEAD agreement."""
    path, identity = witness
    record = {**identity, "sources": files, "validated_at_ns": time.time_ns()}
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                            prefix=".native-inputs-", suffix=".tmp", delete=False) as stream:
        json.dump(record, stream, sort_keys=True)
        temporary = Path(stream.name)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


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
    env = cargo_build_env(python_executable=sys.executable)
    build_inputs = {
        "sources": files,
        "cargo": cargo_version,
        "python_executable": str(Path(sys.executable).resolve()),
        "python_version": sys.version,
        "cargo_incremental": env.get("CARGO_INCREMENTAL"),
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
    # Never share the default lane across worktrees. The source digest belongs
    # in the receipt, while Cargo owns freshness within this worktree's cache.
    cache_identity = json_digest({
        "worktree": str(repo.resolve()), "lane": "python-extension", "cargo": cargo_version,
        "python_executable": build_inputs["python_executable"], "python_version": sys.version,
        "features": list(features),
    })
    target = native_target(output, cache_identity)
    with locked_native_target(target):
        witness = prepare_native_cache(repo, target, cache_identity, files, (crate,), cargo, env,
                                       release=True, offline=offline)
        manifest = crate / "Cargo.toml"
        command = [cargo, "build", "--release", "--locked", "--manifest-path", str(manifest), "--target-dir", str(target)]
        if offline:
            command.append("--offline")
        if features:
            command.extend(("--lib", "--no-default-features", "--features", ",".join(features)))
        subprocess.run(command, cwd=repo, check=True, env=env)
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
            "cargo_target_dir": str(target),
            "cargo_incremental": env.get("CARGO_INCREMENTAL"),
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
        record_native_cache(witness, files)
        return receipt


def _install_artifact(destination, payload, expected_sha, *, mode):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        with NamedTemporaryFile(dir=destination.parent, suffix=".new", delete=False) as staged:
            staged.write(payload)
            if sys.platform != "win32":
                os.fchmod(staged.fileno(), mode)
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
    if sys.platform != "win32" and stat.S_IMODE(destination.stat().st_mode) != mode:
        # Repair artifacts created by older helpers, after verifying their bytes.
        destination.chmod(mode)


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
    env = cargo_build_env(standalone=True)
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
        "cargo_incremental": env.get("CARGO_INCREMENTAL"),
        "cpython_free": True,
    }
    if profile_sha256:
        build_inputs["release_environment"] = release_environment(repo, cargo, profile_sha256)
    build_input_sha256 = json_digest(build_inputs)
    cache_identity = json_digest({
        "worktree": str(repo.resolve()), "lane": "standalone", "cargo": cargo_version,
        "target_triple": resolved_triple, "features": [feature], "release": bool(release),
    })
    target = native_target(output, cache_identity, respect_env=True)
    with locked_native_target(target):
        witness = prepare_native_cache(
            repo, target, cache_identity, files, (runtime_crate, *selected_crates), cargo, env,
            release=release, offline=offline, target_triple=target_triple,
        )
        lockfile = repo / "Cargo.lock"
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
            _install_artifact(installed, payload, sha, mode=stat.S_IMODE(built_path.stat().st_mode))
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
                "cargo_incremental": env.get("CARGO_INCREMENTAL"),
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

        record_native_cache(witness, files)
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
            "cargo_incremental": env.get("CARGO_INCREMENTAL"),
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
