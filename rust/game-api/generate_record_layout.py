"""Pin the Rust save transaction to the Game Record v3 directory layout."""

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import re


CRATE = Path(__file__).resolve().parent
ROOT = CRATE.parents[1]
PERSISTENCE = ROOT / "quorune/persistence.py"
CHECKPOINT = ROOT / "quorune/record_checkpoint.py"
OUTPUT = CRATE / "src/record_layout.rs"


def assignments(source):
    return {node.targets[0].id: node.value for node in ast.parse(source).body
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)}


def read_known(node, names):
    if isinstance(node, ast.Name):
        return names[node.id]
    if isinstance(node, ast.Tuple):
        values = []
        for item in node.elts:
            if isinstance(item, ast.Starred):
                values.extend(read_known(item.value, names))
            else:
                values.append(read_known(item, names))
        return tuple(values)
    return ast.literal_eval(node)


def generate(persistence, checkpoint):
    reference = assignments(persistence)
    checkpoint_globals = assignments(checkpoint)
    names = {key: read_known(checkpoint_globals[key], {}) for key in ("RECORD_SCHEMA_VERSION", "RECORD_JOURNALS")}
    for key in ("_SAVE_RECOVERY_DIRECTORY", "_JOURNAL_RECOVERY_SIZES", "_TERMINAL_REVIEW_PENDING",
                "_REPLACED_RECORD_FILES", "_IN_PLACE_RECORD_FILES"):
        names[key] = read_known(reference[key], names)
    replaced, copied = names["_REPLACED_RECORD_FILES"], names["_IN_PLACE_RECORD_FILES"]
    if (names["RECORD_SCHEMA_VERSION"] != 3 or not set(names["RECORD_JOURNALS"]) <= set(replaced)
            or not {"manifest.json", "checkpoint.json"} <= set(replaced)
            or set(replaced) & set(copied) or len(set((*replaced, *copied))) != len(replaced) + len(copied)):
        raise ValueError("Review the Game Record backup file inventory")
    filenames = (*replaced, *copied, names["_SAVE_RECOVERY_DIRECTORY"], names["_JOURNAL_RECOVERY_SIZES"])
    if any(type(name) is not str or not re.fullmatch(r"[.]?[A-Za-z0-9][A-Za-z0-9_.-]*", name) for name in filenames):
        raise ValueError("Game Record files must be fixed basenames")
    game_id = reference["GAME_ID_RE"]
    expected = r"^[A-Za-z0-9][A-Za-z0-9_-]{7,127}$"
    if not (isinstance(game_id, ast.Call) and ast.unparse(game_id.func) == "re.compile"
            and len(game_id.args) == 1 and not game_id.keywords and ast.literal_eval(game_id.args[0]) == expected):
        raise ValueError("Review the Rust game ID validator")
    output = [
        "// Generated from the Game Record save and checkpoint owners.",
        f'pub const PERSISTENCE_SHA256: &str =\n    "{sha256(persistence).hexdigest()}";',
        f'pub const CHECKPOINT_SHA256: &str =\n    "{sha256(checkpoint).hexdigest()}";',
        "pub const RECORD_SCHEMA_VERSION: u32 = 3;",
        "pub const GAME_ID_LENGTH: (usize, usize) = (8, 128);",
    ]
    for target, source in (("RECOVERY_DIRECTORY", "_SAVE_RECOVERY_DIRECTORY"),
                           ("JOURNAL_PREFIX_SIZES", "_JOURNAL_RECOVERY_SIZES")):
        output.append(f"pub const {target}: &str = {json.dumps(names[source])};")
    for target, files in (("RECORD_JOURNALS", names["RECORD_JOURNALS"]),
                          ("REPLACED_RECORD_FILES", replaced), ("IN_PLACE_RECORD_FILES", copied)):
        declaration = f"pub const {target}: [&str; {len(files)}] = "
        values = ", ".join(json.dumps(name) for name in files)
        if len(values) <= 60 and len(declaration) + len(values) + 3 <= 100:
            output.append(f"{declaration}[{values}];")
        else:
            output.append(declaration + "[")
            output.extend(f"    {json.dumps(name)}," for name in files)
            output.append("];")
    return "\n".join((*output, ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    generated = generate(PERSISTENCE.read_bytes(), CHECKPOINT.read_bytes())
    if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != generated:
        if args.check:
            raise SystemExit("The Rust Game Record layout is stale.")
        OUTPUT.write_text(generated, encoding="utf-8", newline="\n")
