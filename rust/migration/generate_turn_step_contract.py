"""Generate the Rust phase and step indexes from the pinned turn owner."""

import argparse
import ast
from hashlib import sha256
from pathlib import Path
import subprocess

from batch_translate import rust_string
from migration_inventory import git


def generate(source):
    tree = ast.parse(source)
    table = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.AnnAssign)
                 and ast.unparse(node.target) == "TURN_STEPS")
    if not table or len(set(table)) != len(table):
        raise ValueError("The turn owner must define a unique ordered step table")
    names = {
        "UNTAP": ("beginning", "untap"),
        "BEGIN_COMBAT": ("combat", "beginning_combat"),
        "END_COMBAT": ("combat", "end_combat"),
        "POSTCOMBAT_MAIN": ("postcombat_main", "main"),
        "END_STEP": ("ending", "end_step"),
        "CLEANUP": ("ending", "cleanup"),
    }
    rows = ["//! Generated from the pinned turn-step owner.",
            f"//! quorune/turn_step_owner.py SHA-256 {sha256(source).hexdigest()}.",
            "", "pub(super) const TURN_STEPS: &[(&str, &str)] = &["]
    for phase, step in table:
        rows.append(f"    ({rust_string(phase)}, {rust_string(step)}),")
    rows.extend(("];", "", *(f"pub(super) const {name}: usize = {table.index(boundary)};"
                              for name, boundary in names.items()), ""))
    return subprocess.run(("rustfmt", "--edition", "2024", "--emit", "stdout"), check=True,
                          input="\n".join(rows).encode(), stdout=subprocess.PIPE).stdout.replace(b"\r\n", b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = generate(git(args.repo, "show", f"{args.revision}:quorune/turn_step_owner.py"))
    target = args.repo / "rust/game-api/src/turn_step_contract.rs"
    if args.check:
        if target.read_bytes().replace(b"\r\n", b"\n") != result:
            raise SystemExit("The Rust turn-step contract is stale")
    else:
        target.write_bytes(result)
    print(f"Turn-step contract SHA-256 {sha256(result).hexdigest()}")
