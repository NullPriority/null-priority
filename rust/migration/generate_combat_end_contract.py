"""Generate the fresh combat record from the pinned state owner."""

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from batch_translate import rust_string
from migration_inventory import git


def generate(model, extra):
    combat = next(node for node in ast.parse(model).body
                  if isinstance(node, ast.ClassDef) and node.name == "CombatState")
    defaults = {}
    for entry in combat.body:
        if not isinstance(entry, ast.AnnAssign):
            continue
        if isinstance(entry.value, ast.Call) and ast.unparse(entry.value.func) == "field":
            factory = next(arg.value.id for arg in entry.value.keywords if arg.arg == "default_factory")
            defaults[entry.target.id] = {"dict": {}, "list": []}[factory]
        else:
            defaults[entry.target.id] = ast.literal_eval(entry.value)
    serialize = next(node for node in combat.body if isinstance(node, ast.FunctionDef) and node.name == "to_dict")
    for call in ast.walk(serialize):
        if isinstance(call, ast.Call) and ast.unparse(call.func) == "payload.pop":
            key = ast.literal_eval(call.args[0])
            if key != "detached_blocker_ids":
                if defaults[key] not in (None, (), []):
                    raise ValueError(f"Unknown CombatState omission: {key}")
                defaults.pop(key)
    if defaults.pop("detached_blocker_ids") != []:
        raise ValueError("Detached blockers changed shape")
    delay_key = next(ast.literal_eval(node.value) for node in ast.parse(extra).body
                     if isinstance(node, ast.Assign) and [ast.unparse(target) for target in node.targets]
                     == ["MAIN_PHASE_COMBAT_GRANT_FIELD"])
    payload = json.dumps(defaults, sort_keys=True, separators=(",", ":"))
    if '"#' in payload:
        raise ValueError("Unrepresentable combat default")
    rust = ("\n".join([
        "//! Generated from the pinned combat record owner.",
        f"//! quorune/model.py SHA-256 {sha256(model).hexdigest()}.",
        f"//! quorune/extra_combat_model.py SHA-256 {sha256(extra).hexdigest()}.", "",
        f'pub(super) const RESET_COMBAT: &str = r#"{payload}"#;',
        f"pub(super) const COMBAT_GRANT: &str = {rust_string(delay_key)};", "",
    ])).encode()
    return subprocess.run(("rustfmt", "--edition", "2024", "--emit", "stdout"), check=True,
                          input=rust, stdout=subprocess.PIPE).stdout.replace(b"\r\n", b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    paths = ("quorune/model.py", "quorune/extra_combat_model.py")
    result = generate(*(git(args.repo, "show", f"{args.revision}:{path}") for path in paths))
    target = args.repo / "rust/game-api/src/combat_end_contract.rs"
    if args.check:
        if target.read_bytes().replace(b"\r\n", b"\n") != result:
            raise SystemExit("Generated combat end contract is stale")
    else:
        target.write_bytes(result)
    print(f"Combat end contract SHA-256 {sha256(result).hexdigest()}")
