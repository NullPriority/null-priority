"""Build the optional browser Rust module and its WebAssembly bindings."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--projection", action="store_true", help="Include the experimental projection patch engine")
    args = parser.parse_args()
    repo = args.repo.resolve()
    cargo, bindgen = shutil.which("cargo"), shutil.which("wasm-bindgen")
    if cargo is None or bindgen is None:
        raise FileNotFoundError("Cargo and the matching wasm-bindgen CLI are required")
    crate = repo / "rust/browser-runtime"
    output = repo / "web/src/generated/native-browser"
    command = [cargo, "build", "--release", "--locked", "--target", "wasm32-unknown-unknown",
               "--manifest-path", str(crate / "Cargo.toml")]
    if args.offline:
        command.append("--offline")
    if args.projection:
        command.extend(("--features", "projection"))
    subprocess.run(command, check=True, cwd=repo)
    module = crate / "target/wasm32-unknown-unknown/release/quorune_browser_rules.wasm"
    subprocess.run([bindgen, str(module), "--target", "web", "--out-dir", str(output),
                    "--out-name", "quorune_browser_rules"], check=True, cwd=repo)
    print(json.dumps({
        "source_commit": subprocess.check_output(("git", "-C", str(repo), "rev-parse", "HEAD"), text=True).strip(),
        "wasm_bindgen": subprocess.check_output((bindgen, "--version"), text=True).strip(),
        "projection": args.projection,
        "files": {path.name: sha256(path.read_bytes()).hexdigest() for path in sorted(output.iterdir()) if path.is_file()},
    }, indent=2))


if __name__ == "__main__":
    main()
