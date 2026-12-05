"""Lower the pinned Game Record event model and trace policy to standalone Rust."""

import argparse
import ast
import copy
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from typing import Any

from batch_translate import rust_string
from migration_inventory import git


SOURCES = ("quorune/model.py", "quorune/record.py")
RUST_TYPES = {
    "int": "i64",
    "str": "String",
    "str | None": "Option<String>",
    "dict[str, Any]": "serde_json::Map<String, Value>",
    "list[str]": "Vec<String>",
}
COUNTERS = {"event_id", "revision", "turn_sequence"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def set_value(node, bindings):
    if isinstance(node, ast.Name):
        return bindings[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return set_value(node.left, bindings) | set_value(node.right, bindings)
    result = ast.literal_eval(node)
    require(isinstance(result, set) and all(type(item) is str for item in result),
            "Only string-set trace constants can be lowered")
    return result


def event_field(node, fields):
    require(isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "event" and node.attr in fields,
            f"Unrepresented event field: {ast.unparse(node)}")
    return "self." + fields[node.attr]


def projection_source(node, fields):
    if isinstance(node, ast.IfExp):
        copied = node.body
        require(ast.unparse(node.test) == "copy_values" and isinstance(copied, ast.Call)
                and len(copied.args) == 1 and not copied.keywords
                and ast.unparse(copied.func) in {"list", "copy.deepcopy"}
                and ast.dump(copied.args[0]) == ast.dump(node.orelse),
                "The trace projection's copy branch changes its value")
        node = node.orelse
    return event_field(node, fields)


def condition(node, fields, bindings):
    lower = lambda item: condition(item, fields, bindings)
    if isinstance(node, ast.BoolOp):
        operator = " && " if isinstance(node.op, ast.And) else " || "
        return "(" + operator.join(map(lower, node.values)) + ")"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        operand = node.operand
        if isinstance(operand, ast.Attribute):
            return f"{event_field(operand, fields)}.is_empty()"
        return f"!({lower(operand)})"
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        op, compare = node.ops[0], node.comparators[0]
        if isinstance(op, ast.Eq) and ast.unparse(node.left) == "trace_level":
            level = ast.literal_eval(compare)
            require(level in bindings["TRACE_LEVELS"], "Unknown trace level in policy")
            return f"matches!(level, TraceLevel::{level.title()})"
        field = event_field(node.left, fields)
        if isinstance(op, ast.In):
            members = sorted(set_value(compare, bindings))
            require(bool(members), "Empty trace predicate")
            return f"matches!({field}.as_str(), {' | '.join(map(rust_string, members))})"
        if isinstance(op, ast.LtE) and type(value := ast.literal_eval(compare)) is int:
            return f"{field} <= {value}"
    raise ValueError(f"Unrepresented event trace condition: {ast.unparse(node)}")


def rejection_lines(statements, fields, bindings, indent="        "):
    lines = []
    for node in statements:
        if isinstance(node, ast.Return) and ast.unparse(node.value) == "None":
            lines.append(f"{indent}return None;")
        elif isinstance(node, ast.If) and not node.orelse:
            conditional = condition(node.test, fields, bindings)
            lines.extend((f"{indent}if {conditional} {{",
                          *rejection_lines(node.body, fields, bindings, indent + "    "),
                          f"{indent}}}"))
        else:
            raise ValueError(f"Unrepresented event trace statement: {ast.unparse(node)}")
    return lines


def generate(model_source, record_source):
    model, record = ast.parse(model_source), ast.parse(record_source)
    event = next(node for node in model.body if isinstance(node, ast.ClassDef) and node.name == "Event")
    projector = next(node for node in record.body
                     if isinstance(node, ast.FunctionDef) and node.name == "event_for_trace")
    bindings = {}
    for node in record.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            key = ast.unparse(node.targets[0])
            if key in {"TRACE_LEVELS", "_STANDARD_OMIT", "_MINIMAL_OMIT"}:
                bindings[key] = set_value(node.value, bindings)
    levels = sorted(bindings["TRACE_LEVELS"])
    check, *body = projector.body
    require(isinstance(check, ast.If) and ast.unparse(check.test) == "trace_level not in TRACE_LEVELS"
            and not check.orelse and len(check.body) == 1 and isinstance(check.body[0], ast.Raise)
            and ast.unparse(check.body[0].exc.func) == "ValueError"
            and all(level.isascii() and level.isalpha() and level.islower() for level in levels),
            "The trace level guard no longer matches a typed Rust enum")
    assignment, summary, result = body[-3:]
    require(isinstance(assignment, ast.Assign) and [ast.unparse(t) for t in assignment.targets] == ["payload"]
            and isinstance(assignment.value, ast.Dict)
            and isinstance(summary, ast.If) and not summary.orelse and len(summary.body) == 1
            and ast.unparse(summary.body[0]) == "payload['summary'] = event.summary"
            and isinstance(result, ast.Return) and ast.unparse(result.value) == "payload",
            "The event field projection requires an additional lowering")
    keys = [ast.literal_eval(key) for key in assignment.value.keys]
    declarations = {item.target.id: ast.unparse(item.annotation) for item in event.body
                    if isinstance(item, ast.AnnAssign)}
    fields = {key: key for key in declarations}
    mapping = {}
    for key, value in zip(keys, assignment.value.values, strict=True):
        source = projection_source(value, fields).removeprefix("self.")
        require(source not in mapping and key.isascii() and key.isidentifier() and key != "summary",
                "The event wire field is ambiguous")
        mapping[source] = key
    mapping["summary"] = "summary"
    require(mapping.keys() == declarations.keys() and len(set(mapping.values())) == len(mapping),
            "The event wire contract does not account for every field")
    output = [
        "//! Generated by rust/migration/generate_record_events.py.",
        f"//! Python model SHA-256 {sha256(model_source).hexdigest()}.",
        f"//! Python trace SHA-256 {sha256(record_source).hexdigest()}.",
        "",
        "use serde::{Deserialize, Serialize};",
        "use serde_json::Value;",
        "",
        "#[derive(Clone, Copy, Deserialize)]",
        '#[serde(rename_all = "lowercase")]',
        "pub enum TraceLevel {",
        *(f"    {level.title()}," for level in levels),
        "}",
        "",
        "#[derive(Deserialize, Serialize)]",
        "pub struct GameEvent {",
    ]
    for field, wire in mapping.items():
        annotation = declarations[field]
        kind = RUST_TYPES[annotation]
        if field in COUNTERS:
            require(kind == "i64", f"The counter type changed: {field}")
            kind = "u64"
        output.append(f"    pub {wire}: {kind},")
    output.extend((
        "}",
        "",
        "impl GameEvent {",
        "    /// Durable trace rows retain their visibility metadata.",
        "    pub fn trace_row(&self, level: TraceLevel) -> Option<Value> {",
        *rejection_lines(body[:-3], mapping, bindings),
        '        let mut payload = serde_json::to_value(self).expect("event has JSON field types");',
        f"        if !({condition(summary.test, mapping, bindings)}) {{",
        '            payload.as_object_mut().expect("event is an object").remove("summary");',
        "        }",
        "        Some(payload)",
        "    }",
        "}",
        "",
    ))
    rust = subprocess.run(
        ("rustfmt", "--edition", "2024", "--emit", "stdout"), check=True,
        input="\n".join(output).encode(), stdout=subprocess.PIPE,
    ).stdout
    fields = [item for item in event.body if isinstance(item, ast.AnnAssign)]
    regions = [{"path": SOURCES[0], "begin": fields[0].lineno, "end": fields[-1].end_lineno},
               {"path": SOURCES[1], "begin": projector.lineno, "end": projector.end_lineno}]
    return rust.replace(b"\r\n", b"\n"), regions


def reference_projector(record_source):
    owners = []
    for node in ast.parse(record_source).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and ast.unparse(node.targets[0]) in {"TRACE_LEVELS", "_STANDARD_OMIT", "_MINIMAL_OMIT"}):
            owners.append(node)
        if isinstance(node, ast.FunctionDef) and node.name == "event_for_trace":
            owners.append(node)
    namespace = {"Event": SimpleNamespace, "Any": Any, "copy": copy}
    exec(compile(ast.Module(body=owners, type_ignores=[]), SOURCES[1], "exec"), namespace)
    return namespace["event_for_trace"], namespace["TRACE_LEVELS"], namespace["_MINIMAL_OMIT"]


def event_witness(event, reference, levels):
    return {"event": reference(event, "debug"),
            "expected": {level: reference(event, level) for level in sorted(levels)}}


def differential_cases(record_source):
    reference, levels, minimal_omit = reference_projector(record_source)
    codes = minimal_omit | {"combat.attack", "combat.damage", "card.reveal", "record.unknown"}
    details = ({}, {"source": "reference", "numeric": [-1.5, 0, 230], "text": "カード"})
    for index, (code, event_details, importance) in enumerate(product(sorted(codes), details, [-1, 0, 1, 4]), 1):
        event = SimpleNamespace(event_id=index, revision=90, turn_sequence=17, active_player="A",
                                phase="combat", step="declare_attackers", actor="B", code=code,
                                summary="Synthetic trace witness.", details=event_details,
                                visibility=["B", "analyst"], importance=importance,
                                changed_objects=["object-1"], changed_players=["B"])
        yield event_witness(event, reference, levels)


def emit_fixture(repo, revision, destination):
    rows = list(differential_cases(git(repo, "show", f"{revision}:{SOURCES[1]}")))
    return write_witnesses(rows, destination)


def write_witnesses(rows, destination, *, compact=False):
    formatting = {"separators": (",", ":")} if compact else {"indent": 2}
    data = (json.dumps(rows, ensure_ascii=False, **formatting) + "\n").encode()
    destination.write_bytes(data)
    return {"fixtures_sha256": sha256(data).hexdigest(), "fixture_count": len(rows)}


def emit(repo, revision, destination, *, check=False):
    sources = [git(repo, "show", f"{revision}:{path}") for path in SOURCES]
    content, regions = generate(*sources)
    if check:
        require(destination.is_file() and destination.read_bytes().replace(b"\r\n", b"\n") == content,
                "Generated Rust trace policy is stale")
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    return {"output_sha256": sha256(content).hexdigest(), "source_regions": regions,
            "source_sha256": {path: sha256(source).hexdigest()
                              for path, source in zip(SOURCES, sources, strict=True)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(emit(args.repo, args.revision, args.output, check=args.check))
