"""Emit the native positive-path command envelope validation table."""
from hashlib import sha256
import argparse
import ast
import json
from pathlib import Path


RUNTIME = Path(__file__).resolve().parent
SOURCE = RUNTIME.parents[1] / "schemas/command-envelope.schema.json"
SERVER = RUNTIME.parents[1] / "server/game_routes.py"
OUTPUT = RUNTIME.parent / "rule-kernel/src/command_schema.rs"

STRING_FIELDS = ("command_id", "game_id", "decision_id", "action_id", "capability")
COMMAND_PATTERN = "^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"


def command_route(source):
    routes = [
        decorator.args[0].value
        for function in ast.walk(ast.parse(source))
        if isinstance(function, ast.AsyncFunctionDef) and function.name == "submit_command"
        for decorator in function.decorator_list
        if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
        and decorator.func.attr == "post" and decorator.args and isinstance(decorator.args[0], ast.Constant)
        and type(decorator.args[0].value) is str and decorator.args[0].value.isascii()
    ]
    if len(routes) != 1 or routes[0].count("{game_id}") != 1:
        raise ValueError("Expected one literal POST route for game command submission")
    return routes[0]


def generate(source, server):
    schema = json.loads(source)
    properties = schema["properties"]
    if (schema["type"] != "object" or schema["additionalProperties"] is not False
            or set(schema["required"]) != set(properties)
            or set(properties) != {*STRING_FIELDS, "protocol_version", "choices", "expected_view_revision"}
            or properties["choices"] != {"type": "object"}
            or properties["expected_view_revision"] != {"type": "integer", "minimum": 0}
            or properties["command_id"] != {"type": "string", "pattern": COMMAND_PATTERN}):
        raise ValueError("Review changes to the command envelope before generating its Rust validator")
    version = properties["protocol_version"]
    if set(version) != {"const"} or type(version["const"]) is not str or not version["const"].isascii():
        raise ValueError("The command envelope requires a fixed ASCII protocol version")

    lines = [
        "// Generated from schemas/command-envelope.schema.json.",
        f'pub const COMMAND_SCHEMA_SHA256: &str = "{sha256(source).hexdigest()}";',
        f'pub const VERSION: &str = {json.dumps(version["const"])};',
        f"pub const FIELD_COUNT: usize = {len(properties)};",
        f"pub const ENVELOPE_FIELDS: [&str; FIELD_COUNT] = {json.dumps(sorted(properties))};",
        f"pub const GAME_COMMAND_PATH: &str = {json.dumps(command_route(server))};",
        "pub const COMMAND_ID_MAX_LENGTH: usize = 128;",
    ]
    for name in STRING_FIELDS[1:]:
        prop = properties[name]
        if (set(prop) != {"type", "minLength", "maxLength"} or prop["type"] != "string"
                or type(prop["minLength"]) is not int or type(prop["maxLength"]) is not int
                or not 1 <= prop["minLength"] <= prop["maxLength"]):
            raise ValueError(f"Unsupported command envelope field {name}")
        lines.append(f'pub const {name.upper()}: (usize, usize) = ({prop["minLength"]}, {prop["maxLength"]});')
    return "\n".join((*lines, ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the generated Rust rules have drifted")
    args = parser.parse_args()
    generated = generate(SOURCE.read_bytes(), SERVER.read_bytes())
    if not OUTPUT.exists() or OUTPUT.read_text(encoding="ascii") != generated:
        if args.check:
            raise SystemExit("The native command schema is stale. Run generate_command_schema.py to refresh it.")
        OUTPUT.write_text(generated, encoding="ascii", newline="\n")
