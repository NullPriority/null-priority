"""Batch-generate Rust schema models from the exact local JSON contracts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess

from schema_cases import UnsupportedCases, compare_variants, explicit_variants


def external_refs(value):
    if type(value) is dict:
        return any(
            (key in {"$ref", "$dynamicRef"} and type(item) is str and not item.startswith("#"))
            or external_refs(item) for key, item in value.items()
        )
    return type(value) is list and any(external_refs(item) for item in value)


def audit(repo, revision, output, executable, specialize=False):
    git = lambda *values: subprocess.check_output(("git", "-C", str(repo), *values))
    commit = git("rev-parse", "--verify", revision + "^{commit}").decode().strip()
    schemas = [path for path in git("ls-tree", "-r", "--name-only", commit, "schemas").decode().splitlines()
               if path.endswith(".schema.json")]
    inputs = output / "schemas"
    source = output / "src"
    inputs.mkdir(parents=True, exist_ok=True)
    source.mkdir(parents=True, exist_ok=True)
    generated, blocked = [], []
    for path in schemas:
        raw = git("show", f"{commit}:{path}")
        if external_refs(json.loads(raw)):
            blocked.append({"path": path, "reason": "external schema reference"})
            continue
        name = Path(path).name.removesuffix(".schema.json")
        module = name.replace("-", "_")
        local = inputs / Path(path).name
        content = raw
        comparisons = 0
        if specialize:
            original = json.loads(raw)
            try:
                variants = explicit_variants(original)
                if variants is not None:
                    expanded, discriminator, choices = variants
                    comparisons = compare_variants(original, expanded, discriminator, choices)
                    content = json.dumps(expanded, indent=2, ensure_ascii=False).encode()
            except (UnsupportedCases, ValueError):
                pass
        local.write_bytes(content)
        rust = source / (module + ".rs")
        result = subprocess.run((executable, "typify", "--no-builder", "--unknown-crates", "deny",
                                 "--output", str(rust), str(local)), capture_output=True, text=True)
        emitted = rust.read_text(encoding="utf-8") if rust.exists() else ""
        if result.returncode or not re.search(r"\bpub\s+(struct|enum|type)\b", emitted):
            blocked.append({"path": path, "reason": result.stderr[-2000:] or "no generated Rust type"})
            continue
        generated.append({"path": path, "module": module, "schema_sha256": sha256(raw).hexdigest(),
                          "input_sha256": sha256(content).hexdigest(), "conditional_comparisons": comparisons,
                          "rust_sha256": sha256(emitted.encode()).hexdigest()})
    (source / "lib.rs").write_text(
        "\n".join(f'pub mod {entry["module"]};' for entry in generated) + "\n", encoding="utf-8",
    )
    (output / "Cargo.toml").write_text(
        '[package]\nname = "quorune-schema-translation-audit"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n\n'
        '[dependencies]\nserde = { version = "=1.0.229", features = ["derive"] }\nserde_json = "=1.0.154"\n'
        'regress = "=0.12.0"\nregex = "=1.12.4"\nchrono = { version = "=0.4.45", default-features = false, features = ["serde"] }\n',
        encoding="ascii",
    )
    result = {"source_commit": commit, "schemas": len(schemas), "generated": generated, "blocked": blocked}
    (output / "schema-report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"{len(generated)} schema models generated; {len(blocked)} require schema or generator adaptation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--typify", default=shutil.which("cargo-typify"), help="Path to the pinned cargo-typify executable")
    parser.add_argument("--specialize-discriminators", action="store_true",
                        help="Translate and verify mechanically equivalent required-discriminator cases")
    args = parser.parse_args()
    if not args.typify:
        parser.error("Install cargo-typify or pass --typify")
    audit(args.repo, args.revision, args.output.resolve(), args.typify, args.specialize_discriminators)
