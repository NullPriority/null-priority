"""Generate step-mana wire keys and restriction vocabulary from pinned owners."""

import argparse
import ast
from hashlib import sha256
from pathlib import Path
import subprocess

from batch_translate import rust_string
from migration_inventory import git


SOURCES = ("quorune/mana_provenance.py", "quorune/mana_undo.py", "quorune/mana_spend_rules.py",
           "quorune/creature_subtypes.py")


def names(tree, name):
    return [node.value for node in tree.body if isinstance(node, ast.Assign)
            and [ast.unparse(target) for target in node.targets] == [name]]


def literal(tree, name):
    value, = names(tree, name)
    return ast.literal_eval(value)


def array(name, values):
    return f"pub(super) const {name}: &[&str] = &[{', '.join(map(rust_string, values))}];"


def generate(sources):
    provenance, undo, rules, subtypes = map(ast.parse, sources)
    kind = next(node for node in rules.body if isinstance(node, ast.ClassDef) and node.name == "ManaSpendRuleKind")
    kinds = {node.targets[0].id: ast.literal_eval(node.value) for node in kind.body if isinstance(node, ast.Assign)}
    model = next(node for node in rules.body if isinstance(node, ast.ClassDef) and node.name == "ManaSpendRule")
    property_node = next(node for node in model.body if isinstance(node, ast.FunctionDef) and node.name == "requires_choice")
    excluded = property_node.body[0].value.comparators[0]
    lifetimes, = names(rules, "_HASTE_LIFETIMES")
    unbound = set()
    for entry in excluded.elts:
        if isinstance(entry, ast.Starred):
            if ast.unparse(entry.value) != "_HASTE_LIFETIMES":
                raise ValueError("A new mana rule group needs representation")
            unbound.update(key.attr for key in lifetimes.keys)
        else:
            unbound.add(entry.attr)
    vocabulary = {}
    selected = {"_PINNED_CREATURE_SUBTYPES", "CREATURE_SUBTYPES"}
    nodes = [node for node in subtypes.body if isinstance(node, ast.Assign)
             and [ast.unparse(target) for target in node.targets][0] in selected]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), SOURCES[-1], "exec"), vocabulary)
    rows = [
        "//! Generated from the pinned step-mana rules and descriptors.",
        *(f"//! {path} SHA-256 {sha256(source).hexdigest()}." for path, source in zip(SOURCES, sources, strict=True)),
        "",
    ]
    for key, tree, original in (
        ("PROVENANCE_KEY", provenance, "MANA_PROVENANCE_KEY"),
        ("RESTRICTED_KEY", provenance, "_RESTRICTED_MANA_KEY"),
        ("TURN_RED_KEY", provenance, "TURN_POOL_COLOR_STAT"),
        ("LEGACY_RED_KEY", provenance, "RETAIN_RED_MANA_UNTIL_CLEANUP"),
        ("UNDO_KEY", undo, "_STAT_KEY"),
        ("RULE_PREFIX", rules, "_PREFIX"),
        ("SCRY_PREFIX", rules, "_COMMANDER_SCRY_PREFIX"),
        ("COUNTER_PREFIX", rules, "_COMMANDER_ENTRY_COUNTER_PREFIX"),
    ):
        rows.append(f"pub(super) const {key}: &str = {rust_string(literal(tree, original))};")
    rows.extend((
        array("BOUND_RULES", sorted(value for key, value in kinds.items() if key not in unbound)),
        array("UNBOUND_RULES", sorted(kinds[key] for key in unbound)),
        array("CREATURE_SUBTYPES", sorted(vocabulary["CREATURE_SUBTYPES"])),
        "",
    ))
    return subprocess.run(("rustfmt", "--edition", "2024", "--emit", "stdout"), check=True,
                          input="\n".join(rows).encode(), stdout=subprocess.PIPE).stdout.replace(b"\r\n", b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = generate([git(args.repo, "show", f"{args.revision}:{path}") for path in SOURCES])
    path = args.repo / "rust/game-api/src/step_mana_contract.rs"
    if args.check:
        if path.read_bytes().replace(b"\r\n", b"\n") != result:
            raise SystemExit("The step-mana contract is stale")
    else:
        path.write_bytes(result)
    print(f"Step-mana contract SHA-256 {sha256(result).hexdigest()}")
