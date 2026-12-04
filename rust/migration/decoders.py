"""Generate checked Rust readers for closed dataclass wire constructors."""
import ast
from hashlib import sha256
from types import SimpleNamespace
from collections.abc import Mapping

from batch_translate import rust_string


class UnsupportedDecoder(ValueError):
    pass


DECODING_SUPPORT = """
pub trait FromWire: Sized {
    fn read(value: &WireValue) -> Option<Self>;
}
impl FromWire for bool {
    fn read(value: &WireValue) -> Option<Self> {
        match value { WireValue::Boolean(value) => Some(*value), _ => None }
    }
}
impl FromWire for i64 {
    fn read(value: &WireValue) -> Option<Self> {
        match value { WireValue::Integer(value) => Some(*value), _ => None }
    }
}
impl FromWire for f64 {
    fn read(value: &WireValue) -> Option<Self> {
        match value { WireValue::Float(value) => Some(*value), _ => None }
    }
}
impl FromWire for String {
    fn read(value: &WireValue) -> Option<Self> {
        match value { WireValue::Text(value) => Some(value.clone()), _ => None }
    }
}
impl<T: FromWire> FromWire for Option<T> {
    fn read(value: &WireValue) -> Option<Self> {
        if matches!(value, WireValue::Null) { Some(None) } else { T::read(value).map(Some) }
    }
}
impl<T: FromWire> FromWire for Vec<T> {
    fn read(value: &WireValue) -> Option<Self> {
        match value {
            WireValue::Array(values) => values.iter().map(T::read).collect(),
            _ => None,
        }
    }
}
pub fn read_wire_field<T: FromWire>(
    values: &std::collections::BTreeMap<&str, &WireValue>,
    key: &str,
) -> Result<T, ValidationError> {
    values.get(key).and_then(|value| T::read(value)).ok_or(ValidationError {
        kind: "WireRepresentation",
        message: "The field does not have a represented Rust value",
    })
}
"""


def accepts(kind):
    if kind.name in {"bool", "i64", "f64", "String"}:
        return True
    return kind.name in {"Option", "Vec"} and accepts(kind.args[0])


def closed_guard(node, arg, expected):
    if not isinstance(node, ast.If) or node.orelse or len(node.body) != 1:
        raise UnsupportedDecoder("decoder has no single closed-shape guard")
    test = node.test
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or) and len(test.values) == 2:
        mapping, keys = test.values
        if ast.unparse(mapping) not in {f"not isinstance({arg}, Mapping)", f"not isinstance({arg}, dict)"}:
            raise UnsupportedDecoder("decoder has an unsupported mapping check")
    else:
        # A positive native decode already requires an exact dictionary.
        # Preserve the historical error for other values in the Python caller.
        keys = test
    if (not isinstance(keys, ast.Compare) or ast.unparse(keys.left) != f"set({arg})"
            or len(keys.ops) != 1 or not isinstance(keys.ops[0], ast.NotEq)):
        raise UnsupportedDecoder("decoder has an unsupported key check")
    actual = keys.comparators[0]
    if isinstance(actual, ast.Name):
        actual = expected.get(actual.id)
    if not isinstance(actual, ast.Set) or not all(
        isinstance(item, ast.Constant) and type(item.value) is str for item in actual.elts
    ):
        raise UnsupportedDecoder("decoder needs a literal key set")
    error = node.body[0]
    if (not isinstance(error, ast.Raise) or error.cause is not None or not isinstance(error.exc, ast.Call)
            or not isinstance(error.exc.func, ast.Name) or not error.exc.func.id.endswith("Error")
            or len(error.exc.args) != 1 or error.exc.keywords or not isinstance(error.exc.args[0], ast.Constant)
            or type(error.exc.args[0].value) is not str):
        raise UnsupportedDecoder("decoder raises a dynamic error")
    return tuple(sorted({key.value for key in actual.elts})), error.exc.func.id, error.exc.args[0].value


def read_constructor(node, fields, parameter):
    if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Call) or ast.unparse(node.value.func) != "cls":
        raise UnsupportedDecoder("decoder does not construct the declaring type")
    call = node.value
    if not call.args and len(call.keywords) == 1 and call.keywords[0].arg is None and ast.unparse(call.keywords[0].value) in {
        parameter, f"dict({parameter})",
    }:
        return {name: name for name in fields}
    if len(call.args) > len(fields) or any(isinstance(argument, ast.Starred) for argument in call.args):
        raise UnsupportedDecoder("decoder uses an expanded positional argument")
    supplied = [*zip(fields, call.args), *((keyword.arg, keyword.value) for keyword in call.keywords)]
    mapping = {}
    for field, value in supplied:
        if field not in fields or field in mapping:
            raise UnsupportedDecoder("decoder normalizes or computes a field")
        if (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
                and len(value.args) == 1 and not value.keywords):
            representation = {"int": "i64", "float": "f64", "str": "String", "bool": "bool",
                              "list": "Vec", "tuple": "Vec"}
            if representation.get(value.func.id) == fields[field].name:
                # The Rust positive path only accepts values already in the
                # indicated representation. The application retains coercion.
                value = value.args[0]
        key = None
        if isinstance(value, ast.Subscript) and ast.unparse(value.value) == parameter:
            key = value.slice
        elif (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
              and value.func.attr == "get" and ast.unparse(value.func.value) == parameter
              and len(value.args) in (1, 2) and not value.keywords
              and (len(value.args) == 1 or isinstance(value.args[1], ast.Constant))):
            key = value.args[0]
        if not isinstance(key, ast.Constant) or type(key.value) is not str:
            raise UnsupportedDecoder("decoder normalizes or computes a field")
        mapping[field] = key.value
    if set(mapping) != set(fields):
        raise UnsupportedDecoder("decoder uses unrepresented construction defaults")
    return mapping


def compile_decoder(model, validator, *, defer_validation=False):
    method = next((node for node in model.node.body if isinstance(node, ast.FunctionDef) and node.name == "from_dict"), None)
    if method is None:
        raise UnsupportedDecoder("no local from_dict method")
    if (model.node.bases or any(isinstance(node, ast.FunctionDef) and node.name == "__init__" for node in model.node.body)
            or any(not accepts(kind) for _, kind in model.fields)):
        raise UnsupportedDecoder("decoder fields or inherited construction require a typed migration")
    if any(
        isinstance(node, ast.Call) and any(
            keyword.arg == "init" and isinstance(keyword.value, ast.Constant) and keyword.value.value is False
            for keyword in node.keywords
        )
        for node in (*model.node.decorator_list, *(stmt.value for stmt in model.node.body if isinstance(stmt, ast.AnnAssign)))
    ):
        raise UnsupportedDecoder("constructor excludes a declared field")
    keyword_only = any(
        isinstance(node, ast.Call) and any(
            keyword.arg == "kw_only" and isinstance(keyword.value, ast.Constant) and keyword.value.value is True
            for keyword in node.keywords
        )
        for node in (*model.node.decorator_list, *(stmt.value for stmt in model.node.body if isinstance(stmt, ast.AnnAssign)))
    )
    if (validator is None and not defer_validation
            and any(isinstance(node, ast.FunctionDef) and node.name == "__post_init__" for node in model.node.body)):
        raise UnsupportedDecoder("decoder depends on unrepresented field validation")
    args = method.args
    if ([ast.unparse(item) for item in method.decorator_list] != ["classmethod"] or args.vararg or args.kwarg
            or args.kwonlyargs or args.posonlyargs or args.defaults or len(args.args) != 2 or args.args[0].arg != "cls"):
        raise UnsupportedDecoder("decoder signature")
    parameter = args.args[1].arg
    body = method.body[1:] if ast.get_docstring(method, clean=False) is not None else method.body
    if len(body) not in (2, 3):
        raise UnsupportedDecoder("decoder includes preparation or alternative return paths")
    assignments = {}
    if len(body) == 3:
        first = body[0]
        if not isinstance(first, ast.Assign) or len(first.targets) != 1 or not isinstance(first.targets[0], ast.Name):
            raise UnsupportedDecoder("decoder prepares dynamic fields")
        assignments[first.targets[0].id] = first.value
    keys, kind, message = closed_guard(body[-2], parameter, assignments)
    if (keyword_only and isinstance(body[-1], ast.Return) and isinstance(body[-1].value, ast.Call)
            and body[-1].value.args):
        raise UnsupportedDecoder("positional construction is not valid for keyword-only fields")
    mapping = read_constructor(body[-1], dict(model.fields), parameter)
    if set(mapping.values()) != set(keys):
        raise UnsupportedDecoder("decoded fields differ from the checked fields")
    failure = f"super::ValidationError {{ kind: {rust_string(kind)}, message: {rust_string(message)} }}"
    source = [
        f"    impl {model.node.name} {{",
        "        pub fn from_wire(value: &super::WireValue) -> Result<Self, super::ValidationError> {",
        f"            let rejected = || {failure};",
        "            let super::WireValue::Object(rows) = value else { return Err(rejected()); };",
        f"            if rows.len() != {len(keys)} {{ return Err(rejected()); }}",
        "            let values: std::collections::BTreeMap<_, _> = rows.iter().map(|(key, value)| (key.as_str(), value)).collect();",
        "            let expected = [" + ", ".join(rust_string(key) for key in keys) + "];",
        "            if values.keys().copied().ne(expected) { return Err(rejected()); }",
        "            let candidate = Self {",
        *(f"                r#{field}: super::read_wire_field(&values, {rust_string(key)})?," for field, key in mapping.items()),
        "            };",
    ]
    if validator is not None:
        source.append("            candidate.validate()?;")
    source.extend(("            Ok(candidate)", "        }", "    }"))
    return source, method, mapping, (kind, message)


def reference_function(method, name, namespace):
    parameters = [ast.arg(arg=arg.arg) for arg in method.args.args]
    function = ast.FunctionDef(
        name=name,
        args=ast.arguments(posonlyargs=[], args=parameters, kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=method.body,
        decorator_list=[],
        type_params=[],
    )
    exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])),
                 "generated-wire-reference", "exec"), namespace)
    return namespace[name]


def decoder_tests(model, module, decoded, validator, sample_for, wire_literal):
    _, method, mapping, (kind, message) = decoded
    error_names = {kind, *(validator[2] if validator else ())}
    namespace = {"__builtins__": {
        "Mapping": Mapping, "dict": dict, "isinstance": isinstance, "set": set,
        "type": type, "len": len, "bool": bool, "str": str, "int": int, "float": float,
        "list": list, "tuple": tuple,
    }}
    namespace.update({name: type(name, (ValueError,), {}) for name in error_names})
    validate = reference_function(validator[1], "validate", namespace) if validator is not None else None
    decode = reference_function(method, "decode", namespace)
    samples = {field: sample_for(field_kind) for field, field_kind in model.fields}

    def constructor(*positional, **values):
        values = {**dict(zip(samples, positional)), **values}
        if validate:
            validate(SimpleNamespace(**values))
        return values

    def literal_object(rows):
        return "WireValue::Object(vec![" + ", ".join(
            f"(String::from({rust_string(key)}), {wire_literal(value)})" for key, value in rows.items()
        ) + "])"

    proof = []
    rejected = f"ValidationError {{ kind: {rust_string(kind)}, message: {rust_string(message)} }}"
    owner = f"{module}::{model.node.name}"
    for index in range(3):
        offered = {field: variants[index % len(variants)] for field, variants in samples.items()}
        rows = {wire: offered[field][0] for field, wire in mapping.items()}
        candidate = f"{owner}::from_wire(&{literal_object(rows)})"
        try:
            expected = decode(constructor, rows)
        except ValueError as exc:
            error = f"ValidationError {{ kind: {rust_string(type(exc).__name__)}, message: {rust_string(str(exc))} }}"
            proof.append(f"        assert_eq!({candidate}.unwrap_err(), {error});")
        else:
            if expected != {field: offered[field][0] for field in mapping}:
                raise UnsupportedDecoder("reference decoder transformed the offered fields")
            value = owner + " {" + ", ".join(f"r#{name}: {sample[1]}" for name, sample in offered.items()) + "}"
            proof.append(f"        assert_eq!({candidate}.unwrap(), {value});")
    unknown = {wire: samples[field][1][0] for field, wire in mapping.items()}
    unknown["unexpected"] = None
    name = sha256(":".join(model.key).encode()).hexdigest()[:20]
    return [
        f"    #[test]\n    fn check_decoder_{name}() {{",
        *proof,
        f"        assert_eq!({owner}::from_wire(&WireValue::Null).unwrap_err(), {rejected});",
        f"        assert_eq!({owner}::from_wire(&{literal_object(unknown)}).unwrap_err(), {rejected});",
        "    }",
    ]
