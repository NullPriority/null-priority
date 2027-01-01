"""Share a verified editable CPython extension within one Ubuntu source plan."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import runpy
import shutil
import subprocess
import sys
import sysconfig
import tomllib

if __package__:
    from scripts.tooling_io import (
        read_json,
        run_git,
        sha256_file as digest,
        write_json,
    )
else:
    from pathlib import Path as _ToolingPath
    import sys as _tooling_sys
    _tooling_dir = str(_ToolingPath(__file__).resolve().parent)
    if _tooling_dir not in _tooling_sys.path:
        _tooling_sys.path.insert(0, _tooling_dir)
    from tooling_io import (
        read_json,
        run_git,
        sha256_file as digest,
        write_json,
    )

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = "_np_rules_native" + sysconfig.get_config_var("EXT_SUFFIX")


def identity() -> dict:
    def command(*args):
        return subprocess.check_output(args, cwd=ROOT, text=True).strip()

    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise RuntimeError("Native reuse requires Linux x64")
    local_crate_roots = runpy.run_path(str(ROOT / "rust/migration/build_native.py"))["local_crate_roots"]
    crates = local_crate_roots(ROOT, ROOT / "rust/python")
    # The tree binds generated files, Cargo features, backend and build configuration.
    run_git(
        ROOT, "diff", "--quiet", "HEAD", "--",
        "Cargo.toml", "Cargo.lock", "rust-toolchain.toml",
        *(path.relative_to(ROOT).as_posix() for path in crates),
        "pyproject.toml", "quorune", "server",
    )
    return {
        "commit": run_git(ROOT, "rev-parse", "HEAD", text=True, strip=True),
        "tree": run_git(ROOT, "rev-parse", "HEAD^{tree}", text=True, strip=True),
        "lock": digest(ROOT / "Cargo.lock"),
        "profile": "pip-editable",
        "rustc": command("rustc", "-vV"),
        "cargo": command("cargo", "-V"),
        "python": sys.version,
        "soabi": sysconfig.get_config_var("SOABI"),
        "extension": EXTENSION,
        "libc": list(platform.libc_ver()),
        "environment": {key: os.environ.get(key) for key in (
            "GITHUB_REPOSITORY", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA",
            "ImageOS", "ImageVersion", "RUNNER_ARCH", "RUSTFLAGS", "CARGO_BUILD_TARGET",
            "CARGO_ENCODED_RUSTFLAGS", "CARGO_PROFILE_DEV_OPT_LEVEL", "CC", "CFLAGS",
        )},
    }


def verify_loaded(expected: str) -> None:
    import quorune
    import quorune.rules
    import server
    from quorune.native_rules import native

    for module, package in ((quorune, "quorune"), (quorune.rules, "quorune/rules"),
                            (server, "server")):
        if Path(module.__file__).resolve() != ROOT / package / "__init__.py":
            raise RuntimeError(f"Unexpected checkout package {module.__file__}")
    if native is None or Path(native.__file__).resolve() != ROOT / EXTENSION:
        raise RuntimeError("Expected the checkout native extension")
    if digest(Path(native.__file__)) != expected:
        raise RuntimeError("Loaded native extension hash mismatch")
    marker = object()
    if native.same_ordered_objects([marker], (marker,)) is not True:
        raise RuntimeError("Native identity probe failed")


def publish(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=False)
    binary = directory / EXTENSION
    shutil.copyfile(ROOT / EXTENSION, binary)
    checksum = digest(binary)
    # The editable install can map packages without putting the checkout
    # (and its top-level PyO3 binary) on sys.path for a scripts/ entrypoint.
    # Limit the extra path to producer verification. Consumers still run
    # their isolated -I probe against the actual installed environment.
    sys.path.insert(0, str(ROOT))
    try:
        verify_loaded(checksum)
    finally:
        sys.path.pop(0)
    manifest = directory / "manifest.json"
    write_json(
        manifest,
        {"identity": identity(), "sha256": checksum},
        indent=None,
        sort_keys=True,
        trailing_newline=False,
        mkdir=False,
    )
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"manifest_sha256={digest(manifest)}", file=stream)


def validate(directory: Path, expected: str) -> str | None:
    manifest = directory / "manifest.json"
    if digest(manifest) != expected:
        raise ValueError("Native manifest hash mismatch")
    metadata = read_json(manifest)
    current = identity()
    if metadata["identity"] != current:
        print("Native reuse skipped for mismatched inputs:",
              [k for k in current if metadata["identity"].get(k) != current[k]])
        return None
    if metadata["sha256"] != digest(directory / EXTENSION):
        raise ValueError("Native binary hash mismatch")
    return metadata["sha256"]


def install(directory: Path) -> None:
    expected = os.environ.get("NATIVE_MANIFEST_SHA256")
    checksum = validate(directory, expected) if expected else None
    pip = [sys.executable, "-m", "pip", "install", "-r", "requirements-dev.txt"]
    if checksum:
        print("Installing dependencies with verified Plan extension", flush=True)
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        subprocess.run([*pip, *project["project"]["dependencies"]], check=True)
        with (ROOT / EXTENSION).open("xb") as target, (directory / EXTENSION).open("rb") as source:
            shutil.copyfileobj(source, target)
    else:
        print("Building local editable extension", flush=True)
        subprocess.run([*pip, "-e", "."], check=True)
        checksum = digest(ROOT / EXTENSION)
    if digest(ROOT / EXTENSION) != checksum:
        raise RuntimeError("Installed native extension hash mismatch")
    # Editable finders may only map packages, leaving the top-level PyO3
    # extension unavailable with -I. Both paths need the same import contract.
    pth = Path(sysconfig.get_path("purelib")) / "quorune-ci.pth"
    pth.write_text(f"{ROOT}\n", encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "probe", checksum],
                   cwd=os.environ["RUNNER_TEMP"], check=True)
    subprocess.run([sys.executable, "-I", "-m", "quorune", "--help"],
                   cwd=os.environ["RUNNER_TEMP"], check=True, stdout=subprocess.DEVNULL)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as stream:
        print(f"QUORUNE_CI_NATIVE_SHA256={checksum}", file=stream)


if __name__ == "__main__":
    action, value = sys.argv[1:]
    if action == "publish":
        publish(Path(value))
    elif action == "install":
        install(Path(value))
    elif action == "probe":
        verify_loaded(value)
    else:
        raise SystemExit(f"Unknown action {action}")
