"""Translate pinned Python dataclass field models into Rust in bulk."""
import argparse
import ast
from collections import Counter
from dataclasses import dataclass
from difflib import unified_diff
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import subprocess
from types import SimpleNamespace

from migration_inventory import read_blob
from batch_translate import rust_string
from decoders import DECODING_SUPPORT, UnsupportedDecoder, compile_decoder, decoder_tests
from validators import VALIDATION_SUPPORT, UnsupportedValidation, compile_validation, verification_cases, whitespace_support


class Unrepresented(ValueError):
    pass


SCALARS = {"int": "i64", "float": "f64", "bool": "bool", "str": "String", "bytes": "Vec<u8>"}
SEQUENCES = {"list", "tuple", "Sequence", "Iterable"}
MAPPINGS = {"Mapping", "dict", "Dict", "MutableMapping"}
SETS = {"frozenset", "set", "FrozenSet", "Set"}


@dataclass(frozen=True, slots=True)
class Type:
    name: str
    args: tuple["Type", ...] = ()
    model: tuple[str, str] | None = None

    @property
    def references(self):
        result = {self.model} if self.model is not None else set()
        for arg in self.args:
            result.update(arg.references)
        return result


@dataclass(slots=True)
class Module:
    path: str
    tree: ast.Module
    blob: str
    imports: dict[str, tuple[str, str]]
    aliases: dict[str, ast.expr]


@dataclass(slots=True)
class Model:
    key: tuple[str, str]
    node: ast.ClassDef
    module: Module
    fields: tuple[tuple[str, Type], ...] = ()


def module_path(path):
    parts = PurePosixPath(path).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imported_names(module, path, tree):
    package = module.split(".") if path.endswith("/__init__.py") else module.split(".")[:-1]
    names = {}
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level:
            owner = ".".join([*package[:len(package) + 1 - node.level], *(node.module or "").split(".")]).strip(".")
        else:
            owner = node.module
        for alias in node.names:
            if alias.name != "*":
                names[alias.asname or alias.name] = (owner, alias.name)
    return names


def is_dataclass(node):
    if not isinstance(node, ast.ClassDef):
        return False
    for decorator in node.decorator_list:
        function = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(function, ast.Name) and function.id == "dataclass":
            return True
    return False


def annotation(node, scope, models, enums, resolving=frozenset()):
    parse = lambda part: annotation(part, scope, models, enums, resolving)
    module = module_path(scope.path)
    if isinstance(node, ast.Constant):
        if node.value is None:
            return Type("unit")
        if type(node.value) is str:
            return parse(ast.parse(node.value, mode="eval").body)
    if isinstance(node, ast.Name):
        if node.id in SCALARS:
            return Type(SCALARS[node.id])
        key = scope.imports.get(node.id, (module, node.id))
        if key in models:
            return Type("model", model=key)
        if key in enums:
            return Type("enum", model=key)
        if key == ("quorune.replacement.immutable", "FrozenMap"):
            return Type("FrozenMap")
        if node.id in scope.aliases and node.id not in resolving:
            return annotation(scope.aliases[node.id], scope, models, enums, resolving | {node.id})
        raise Unrepresented("named type:" + node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        arms = (parse(node.left), parse(node.right))
        not_null = [kind for kind in arms if kind.name != "unit"]
        if len(not_null) == 1:
            return Type("Option", tuple(not_null))
        raise Unrepresented("union variants")
    if isinstance(node, ast.Subscript):
        if isinstance(node.value, ast.Name):
            outer = node.value.id
        elif isinstance(node.value, ast.Attribute):
            outer = node.value.attr
        else:
            raise Unrepresented("generic origin")
        parts = tuple(node.slice.elts) if isinstance(node.slice, ast.Tuple) else (node.slice,)
        if outer in SEQUENCES:
            if len(parts) == 1 or (len(parts) == 2 and isinstance(parts[1], ast.Constant) and parts[1].value is Ellipsis):
                return Type("Vec", (parse(parts[0]),))
            if outer == "tuple":
                return Type("tuple", tuple(parse(part) for part in parts))
        if outer in MAPPINGS and len(parts) == 2:
            key, value = map(parse, parts)
            if key.name in {"String", "i64", "bool"}:
                return Type("std::collections::BTreeMap", (key, value))
            raise Unrepresented("mapping key is not a represented ordered scalar")
        if outer in SETS and len(parts) == 1:
            part = parse(parts[0])
            if part.name in {"String", "i64", "bool"}:
                return Type("std::collections::BTreeSet", (part,))
            raise Unrepresented("set element is not a represented ordered scalar")
        if outer == "Optional" and len(parts) == 1:
            return Type("Option", (parse(parts[0]),))
        if outer == "Literal" and all(isinstance(part, ast.Constant) for part in parts):
            # Literal values require validation even when the Rust field shape fits.
            primitive = {type(part.value).__name__ for part in parts}
            if len(primitive) == 1 and primitive.issubset(SCALARS):
                return Type(SCALARS[primitive.pop()])
        raise Unrepresented("generic type:" + outer)
    raise Unrepresented("annotation:" + type(node).__name__)


def fields_for(model, models, enums, inherited=frozenset()):
    if (len(model.node.bases) > 1 or model.node.keywords or not model.node.name.isascii()
            or model.key in inherited):
        raise Unrepresented("multiple dataclass bases, metaclass, or recursive inheritance")
    fields = {}
    if model.node.bases:
        base = annotation(model.node.bases[0], model.module, models, enums)
        if base.name != "model":
            raise Unrepresented("the dataclass base is not an ordinary dataclass")
        parent = models[base.model]
        fields.update(fields_for(parent, models, enums, inherited | {model.key}))
    for node in model.node.body:
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        declared = node.annotation
        if isinstance(declared, ast.Subscript) and isinstance(declared.value, ast.Name) and declared.value.id in {"ClassVar", "InitVar"}:
            if declared.value.id == "InitVar":
                raise Unrepresented("initialization-only input")
            continue
        if not node.target.id.isascii():
            raise Unrepresented("non-ASCII field name")
        fields[node.target.id] = annotation(declared, model.module, models, enums)
    if not fields:
        raise Unrepresented("no declared data fields")
    return tuple(fields.items())


def enum_values(node):
    if not isinstance(node, ast.ClassDef) or node.keywords or not node.name.isascii():
        return None
    bases = tuple(ast.unparse(base) for base in node.bases)
    scalar = {
        ("IntEnum",): int, ("StrEnum",): str, ("str", "Enum"): str, ("int", "Enum"): int,
    }.get(bases)
    if scalar is None:
        return None
    members = []
    for statement in node.body:
        if isinstance(statement, ast.Assign) and statement.targets and isinstance(statement.targets[0], ast.Name):
            name = statement.targets[0].id
            if not name.startswith("_"):
                if (len(statement.targets) != 1 or not isinstance(statement.value, ast.Constant)
                        or type(statement.value.value) is not scalar or not name.isascii()
                        or name in {"Self", "self", "super", "crate"}
                        or (scalar is int and not -(2**63) <= statement.value.value < 2**63)):
                    return None
                members.append((name, statement.value.value))
    if not members or len({value for _, value in members}) != len(members):
        return None
    return members


def load_modules(repo, commit):
    git = lambda *args: subprocess.check_output(("git", "-C", str(repo), *args))
    entries = git("ls-tree", "-r", "-z", commit, "quorune", "server").split(b"\0")
    with subprocess.Popen(("git", "-C", str(repo), "cat-file", "--batch"),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as stream:
        for entry in entries:
            if not entry:
                continue
            detail, name = entry.split(b"\t", 1)
            mode, kind, oid = detail.split()
            path = name.decode("utf-8")
            if not path.endswith(".py") or kind != b"blob" or mode == b"120000":
                continue
            source = read_blob(stream, oid)
            tree = ast.parse(source, filename=path)
            aliases = {node.name.id: node.value for node in tree.body if isinstance(node, ast.TypeAlias)}
            for node in tree.body:
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    aliases.setdefault(node.targets[0].id, node.value)
            module = module_path(path)
            yield module, Module(path, tree, oid.decode(), imported_names(module, path, tree), aliases)
        stream.stdin.close()
        if stream.wait() != 0:
            raise RuntimeError("The pinned source tree could not be read")


def rust_module(module):
    readable = module.rsplit(".", 1)[-1].replace("-", "_")
    return "model_" + readable + "_" + sha256(module.encode()).hexdigest()[:8]


def reachable(graph, start, target):
    seen, pending = set(), [start]
    while pending:
        current = pending.pop()
        if current == target:
            return True
        if current not in seen:
            seen.add(current)
            pending.extend(graph[current] - seen)
    return False


def rust_type(kind, owner, graph, indirect=False):
    if kind.model is not None:
        module, name = kind.model
        out = f"super::{rust_module(module)}::{name}"
        return f"Box<{out}>" if kind.name == "model" and not indirect and reachable(graph, kind.model, owner) else out
    if kind.name == "FrozenMap":
        return "super::FrozenMap"
    if kind.name == "unit":
        return "()"
    if not kind.args:
        return kind.name
    child_indirect = indirect or kind.name in {"Vec", "std::collections::BTreeMap", "std::collections::BTreeSet"}
    args = ", ".join(rust_type(arg, owner, graph, child_indirect) for arg in kind.args)
    if kind.name == "tuple":
        return f"({args}{',' if len(kind.args) == 1 else ''})"
    return f"{kind.name}<{args}>"


WIRE_SUPPORT = """
#[derive(Debug, Clone, PartialEq)]
pub enum WireValue {
    Null,
    Boolean(bool),
    Integer(i64),
    WideInteger(String),
    Float(f64),
    Text(String),
    Array(Vec<WireValue>),
    Object(Vec<(String, WireValue)>),
}

pub type FrozenMap = std::collections::BTreeMap<String, WireValue>;

pub trait ToWire {
    fn wire(&self) -> WireValue;
}

impl ToWire for bool { fn wire(&self) -> WireValue { WireValue::Boolean(*self) } }
impl ToWire for i64 { fn wire(&self) -> WireValue { WireValue::Integer(*self) } }
impl ToWire for f64 { fn wire(&self) -> WireValue { WireValue::Float(*self) } }
impl ToWire for String { fn wire(&self) -> WireValue { WireValue::Text(self.clone()) } }
impl<T: ToWire> ToWire for Vec<T> {
    fn wire(&self) -> WireValue { WireValue::Array(self.iter().map(ToWire::wire).collect()) }
}
impl<T: ToWire> ToWire for Option<T> {
    fn wire(&self) -> WireValue { self.as_ref().map_or(WireValue::Null, ToWire::wire) }
}
"""


def own_field(node, fields):
    if not (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "self" and node.attr in fields):
        raise Unrepresented("wire expression is not a direct field")
    return f"self.r#{node.attr}", fields[node.attr]


def is_wire_field(kind):
    return kind.name in {"bool", "i64", "f64", "String"} or (
        kind.name in {"Option", "Vec"} and is_wire_field(kind.args[0])
    )


def wire_expression(node, fields, required):
    if isinstance(node, ast.Constant):
        value = node.value
        if value is None:
            return "WireValue::Null"
        if type(value) is bool:
            return f"WireValue::Boolean({str(value).lower()})"
        if type(value) is int and -(2**63) <= value < 2**63:
            return f"WireValue::Integer({value}i64)"
        if type(value) is str:
            return f"WireValue::Text(String::from({rust_string(value)}))"
    if isinstance(node, ast.Attribute):
        if node.attr == "value" and isinstance(node.value, ast.Attribute):
            field, kind = own_field(node.value, fields)
            if kind.name == "enum":
                return f"{field}.wire()"
        field, kind = own_field(node, fields)
        if is_wire_field(kind):
            return f"{field}.wire()"
    if isinstance(node, (ast.List, ast.Tuple)):
        items = ", ".join(wire_expression(item, fields, required) for item in node.elts)
        return f"WireValue::Array(vec![{items}])"
    if isinstance(node, ast.IfExp):
        condition = wire_condition(node.test, fields)
        yes = wire_expression(node.body, fields, required)
        no = wire_expression(node.orelse, fields, required)
        return f"if {condition} {{ {yes} }} else {{ {no} }}"
    if isinstance(node, ast.Call) and not node.keywords:
        if isinstance(node.func, ast.Name) and node.func.id == "thaw_value" and len(node.args) == 1:
            field, kind = own_field(node.args[0], fields)
            if kind.name == "FrozenMap":
                return f"WireValue::Object({field}.iter().map(|(key, value)| (key.clone(), value.clone())).collect())"
        if (isinstance(node.func, ast.Name) and node.func.id in {"list", "tuple"} and len(node.args) == 1):
            field, kind = own_field(node.args[0], fields)
            if kind.name == "Vec" and is_wire_field(kind):
                return f"{field}.wire()"
        if (isinstance(node.func, ast.Attribute) and node.func.attr == "to_dict" and not node.args):
            field, kind = own_field(node.func.value, fields)
            if kind.model is not None:
                required.add(kind.model)
                return f"{field}.to_wire()"
    if isinstance(node, ast.ListComp) and len(node.generators) == 1:
        gen = node.generators[0]
        if (not gen.ifs and not gen.is_async and isinstance(gen.target, ast.Name)
                and isinstance(node.elt, ast.Call) and not node.elt.args and not node.elt.keywords
                and isinstance(node.elt.func, ast.Attribute) and node.elt.func.attr == "to_dict"
                and isinstance(node.elt.func.value, ast.Name) and node.elt.func.value.id == gen.target.id):
            field, kind = own_field(gen.iter, fields)
            if kind.name == "Vec" and kind.args[0].model is not None:
                required.add(kind.args[0].model)
                return f"WireValue::Array({field}.iter().map(|item| item.to_wire()).collect())"
    if isinstance(node, ast.Dict):
        items = []
        for key, value in zip(node.keys, node.values):
            if not isinstance(key, ast.Constant) or type(key.value) is not str:
                raise Unrepresented("dynamic nested wire keys")
            items.append(f"(String::from({rust_string(key.value)}), {wire_expression(value, fields, required)})")
        return "WireValue::Object(vec![" + ", ".join(items) + "])"
    raise Unrepresented("wire expression:" + type(node).__name__)


def wire_condition(node, fields):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return f"!({wire_condition(node.operand, fields)})"
    if isinstance(node, ast.Attribute):
        field, kind = own_field(node, fields)
        if kind.name == "bool":
            return field
        if kind.name in {"String", "Vec"}:
            return f"!{field}.is_empty()"
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Is, ast.IsNot)):
        field, kind = own_field(node.left, fields)
        right = node.comparators[0]
        if kind.name == "Option" and isinstance(right, ast.Constant) and right.value is None:
            condition = "is_some" if isinstance(node.ops[0], ast.IsNot) else "is_none"
            return f"{field}.{condition}()"
    raise Unrepresented("wire condition")


def wire_members(node, fields, dependencies, depth=3):
    if not isinstance(node, ast.Dict):
        raise Unrepresented("dynamic wire output")
    prefix = "    " * depth
    messages = []
    for key, value in zip(node.keys, node.values):
        if isinstance(key, ast.Constant) and type(key.value) is str:
            expression = wire_expression(value, fields, dependencies)
            messages.append(f"{prefix}rows.push((String::from({rust_string(key.value)}), {expression}));")
        elif key is None and isinstance(value, ast.IfExp):
            condition = wire_condition(value.test, fields)
            chosen = wire_members(value.body, fields, dependencies, depth + 1)
            other = wire_members(value.orelse, fields, dependencies, depth + 1)
            messages.extend((f"{prefix}if {condition} {{", *chosen, f"{prefix}}}"))
            if other:
                messages.extend((f"{prefix}else {{", *other, f"{prefix}}}"))
        elif key is None and isinstance(value, ast.Dict):
            messages.extend(wire_members(value, fields, dependencies, depth))
        else:
            raise Unrepresented("dictionary unpacking or dynamic wire key")
    return messages


def compile_wire(model):
    method = next((node for node in model.node.body if isinstance(node, ast.FunctionDef) and node.name == "to_dict"), None)
    if method is None:
        raise Unrepresented("no to_dict method")
    args = method.args
    if (method.decorator_list or args.vararg or args.kwarg or args.kwonlyargs
            or args.posonlyargs or args.defaults or len(args.args) != 1 or args.args[0].arg != "self"):
        raise Unrepresented("wire signature")
    statements = method.body[1:] if ast.get_docstring(method, clean=False) is not None else method.body
    if len(statements) != 1 or not isinstance(statements[0], ast.Return):
        raise Unrepresented("wire method has preparation statements")
    dependencies = set()
    fields = wire_members(statements[0].value, dict(model.fields), dependencies)
    body = [
        f"    impl {model.node.name} {{",
        "        pub fn to_wire(&self) -> WireValue {",
        "            let mut rows = Vec::new();" if fields else "            let rows = Vec::new();",
        *fields,
        "            WireValue::Object(rows)",
        "        }",
        "    }",
    ]
    return body, dependencies, method.lineno


def model_samples(kind):
    if kind.name == "i64":
        return [(0, "0"), (3, "3"), (-2, "-2")]
    if kind.name == "f64":
        return [(0.0, "0.0"), (1.25, "1.25"), (-1.5, "-1.5")]
    if kind.name == "bool":
        return [(False, "false"), (True, "true"), (False, "false")]
    if kind.name == "String":
        return [(value, f"String::from({rust_string(value)})") for value in ("", "sample", "a/Ω")]
    if kind.name == "Option":
        more = model_samples(kind.args[0])
        return [(None, "None"), *((value, f"Some({rust})") for value, rust in more[1:])]
    if kind.name == "Vec":
        more = model_samples(kind.args[0])
        return [([], "vec![]"), *[([value], f"vec![{rust}]") for value, rust in more[1:]]]
    if kind.name in {"std::collections::BTreeMap", "std::collections::BTreeSet"}:
        value = {} if kind.name.endswith("Map") else set()
        return [(value, f"{kind.name}::new()")] * 3
    if kind.name == "FrozenMap":
        return [({}, "super::FrozenMap::new()")] * 3
    raise Unrepresented("named or compound input for a generated wire proof")


def expected_wire(value):
    if value is None:
        return "WireValue::Null"
    if type(value) is bool:
        return f"WireValue::Boolean({str(value).lower()})"
    if type(value) is int:
        return f"WireValue::Integer({value})"
    if type(value) is float:
        return f"WireValue::Float({value})"
    if type(value) is str:
        return f"WireValue::Text(String::from({rust_string(value)}))"
    if type(value) in (list, tuple):
        return "WireValue::Array(vec![" + ", ".join(expected_wire(item) for item in value) + "])"
    if type(value) is dict:
        pairs = (f"(String::from({rust_string(name)}), {expected_wire(item)})" for name, item in value.items())
        return "WireValue::Object(vec![" + ", ".join(pairs) + "])"
    raise Unrepresented("differential output type")


def wire_tests(model, module):
    samples = {name: model_samples(kind) for name, kind in model.fields}
    method = next(node for node in model.node.body if isinstance(node, ast.FunctionDef) and node.name == "to_dict")
    reference = ast.FunctionDef(
        name="reference",
        args=ast.arguments(posonlyargs=[], args=[ast.arg(arg="self")], kwonlyargs=[], kw_defaults=[], defaults=[]),
        body=method.body,
        decorator_list=[],
        type_params=[],
    )
    namespace = {"__builtins__": {"list": list, "tuple": tuple}, "thaw_value": lambda value: value}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[reference], type_ignores=[])), model.module.path, "exec"), namespace)
    checks = []
    for sample in range(3):
        fields = {name: variants[sample % len(variants)] for name, variants in samples.items()}
        candidate = f"{module}::{model.node.name} {{"
        candidate += ", ".join(f"r#{name}: {rust}" for name, (_, rust) in fields.items()) + "}"
        expected = namespace["reference"](SimpleNamespace(**{name: value for name, (value, _) in fields.items()}))
        checks.append(f"        assert_eq!({candidate}.to_wire(), {expected_wire(expected)});")
    name = sha256(":".join(model.key).encode()).hexdigest()[:20]
    return [f"    #[test]\n    fn check_wire_{name}() {{", *checks, "    }"]


PYTHON_WIRE = """
#[cfg(feature = "python")]
pub mod python {
    use super::*;
    use pyo3::prelude::*;
    use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PyString, PyTuple};
    use pyo3::IntoPyObjectExt;

    fn sequence<T>(
        value: &Bound<'_, PyAny>,
        read: impl Fn(&Bound<'_, PyAny>) -> Option<T>,
    ) -> Option<Vec<T>> {
        if let Ok(values) = value.cast_exact::<PyTuple>() {
            return values.iter().map(|item| read(&item)).collect();
        }
        value.cast_exact::<PyList>().ok()?.iter().map(|item| read(&item)).collect()
    }

    fn to_python(value: WireValue, py: Python<'_>) -> PyResult<Py<PyAny>> {
        match value {
            WireValue::Null => Ok(py.None()),
            WireValue::Boolean(value) => value.into_py_any(py),
            WireValue::Integer(value) => value.into_py_any(py),
            WireValue::WideInteger(value) => {
                Ok(py.get_type::<PyInt>().call1((value,))?.unbind())
            }
            WireValue::Float(value) => value.into_py_any(py),
            WireValue::Text(value) => value.into_py_any(py),
            WireValue::Array(values) => {
                let values = values.into_iter().map(|value| to_python(value, py)).collect::<PyResult<Vec<_>>>()?;
                values.into_py_any(py)
            }
            WireValue::Object(rows) => {
                let object = PyDict::new(py);
                for (key, value) in rows {
                    object.set_item(key, to_python(value, py)?)?;
                }
                Ok(object.into_any().unbind())
            }
        }
    }
"""


def python_field(kind, source):
    scalars = {"String": "PyString", "bool": "PyBool", "i64": "PyInt", "f64": "PyFloat"}
    if kind.name in scalars:
        python = scalars[kind.name]
        if kind.name == "String":
            return f"({source}).cast_exact::<{python}>().ok()?.to_str().ok().map(str::to_owned)"
        return f"({source}).cast_exact::<{python}>().ok()?.extract::<{kind.name}>().ok()"
    if kind.name == "Option":
        value = python_field(kind.args[0], "item")
        return f"optional({source}, |item| {value})"
    if kind.name == "Vec":
        value = python_field(kind.args[0], "item")
        return f"sequence({source}, |item| {value})"
    raise Unrepresented("Python binding requires a scalar or a represented scalar container")


def python_wire_is_exact(model):
    fields = dict(model.fields)
    method = next(node for node in model.node.body if isinstance(node, ast.FunctionDef) and node.name == "to_dict")
    parents = {child: node for node in ast.walk(method) for child in ast.iter_child_nodes(node)}
    for node in ast.walk(method):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tuple":
            return False
        if (not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Name) or node.value.id != "self"
                or node.attr not in fields):
            continue
        kind = fields[node.attr]
        if kind.name == "Option":
            kind = kind.args[0]
        if kind.name != "Vec":
            continue
        element = kind.args[0]
        if element.name == "Option":
            element = element.args[0]
        if element.name not in {"bool", "i64", "f64", "String"}:
            return False
        parent = parents[node]
        if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) and parent.func.id == "list":
            continue
        if isinstance(parent, (ast.UnaryOp, ast.Compare)) or (
            isinstance(parent, ast.IfExp) and parent.test is node
        ):
            continue
        return False
    return True


def export_name(class_name):
    return "wire_" + "".join("_" + char.lower() if index and char.isupper() else char.lower()
                             for index, char in enumerate(class_name))


def emit_wire_bindings(present, serializers, graph, selection, output):
    paths = {f"{model.module.path}:{model.node.name}": key for key, model in present.items()}
    assembly = ["// Generated by batch_models.py from the pinned Python wire owners.", WIRE_SUPPORT]
    methods, registrations, used_types, used_exports = [], [], set(), set()
    for name in selection:
        key = paths.get(name)
        if key not in serializers or serializers[key][1] or key in used_types:
            raise Unrepresented(f"No standalone native wire binding for {name}")
        used_types.add(key)
        model = present[key]
        if not python_wire_is_exact(model):
            raise Unrepresented(f"Native wire binding could change Python container types for {name}")
        assembly.extend((
            f"// Source {name} blob {model.module.blob}.",
            "#[derive(Debug, Clone, PartialEq)]",
            f"pub struct {model.node.name} {{",
            *(f"    pub r#{field}: {rust_type(kind, key, graph)}," for field, kind in model.fields),
            "}",
            *serializers[key][0],
        ))
        export = export_name(model.node.name)
        if export in used_exports:
            raise Unrepresented(f"Duplicate native export {export}")
        used_exports.add(export)
        methods.extend((
            "    #[pyfunction]",
            f"    pub fn {export}(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {{",
            f"        let model = {model.node.name} {{",
            *(f'            r#{field}: {python_field(kind, f"&value.getattr({rust_string(field)}).ok()?")}?,'
              for field, kind in model.fields),
            "        };",
            "        to_python(model.to_wire(), value.py()).ok()",
            "    }",
        ))
        registrations.append(f"        module.add_function(wrap_pyfunction!({export}, module)?)?;")
    assembly.extend((PYTHON_WIRE, """
    fn optional<T>(value: &Bound<'_, PyAny>, read: impl FnOnce(&Bound<'_, PyAny>) -> Option<T>) -> Option<Option<T>> {
        if value.is_none() { Some(None) } else { read(value).map(Some) }
    }
""", *methods, "",
        "    pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {",
        *registrations, "        Ok(())", "    }", "}", "",
    ))
    output.write_text("\n".join(assembly), encoding="utf-8", newline="\n")


def verify_adapter_route(model_name, source, helper):
    namespace = {helper: lambda name, owner: {"native": name}}
    exec(
        "from dataclasses import dataclass\n"
        "@dataclass(slots=True)\n"
        f"class {model_name}:\n"
        "    def to_dict(self):\n"
        + "".join(source)
        + "        return {'reference': True}\n",
        namespace,
    )
    cls = namespace[model_name]
    if cls().to_dict() != {"native": export_name(model_name)}:
        raise ValueError(f"The generated adapter does not reach Rust for {model_name}")
    if type("Specialized", (cls,), {})().to_dict() != {"reference": True}:
        raise ValueError(f"The generated adapter changes subclass dispatch for {model_name}")


def emit_adapter_patch(repo, present, selection, already_wired, output):
    paths = {f"{model.module.path}:{model.node.name}": model for model in present.values()}
    staged = {}
    for name in selection:
        if name in already_wired:
            continue
        model = paths[name]
        staged.setdefault(model.module.path, []).append(model)
    patches = []
    global_alias = "_generated_wire"
    for path, models in sorted(staged.items()):
        owner = models[0].module
        baseline = subprocess.check_output(("git", "-C", str(repo), "cat-file", "blob", owner.blob)).decode("utf-8")
        if global_alias in baseline:
            raise Unrepresented(f"Adapter helper name already exists in {path}")
        additions = {}
        replacements = {}
        top = [node for node in owner.tree.body if not (
            isinstance(node, ast.ImportFrom) and node.module == "__future__"
            or isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and type(node.value.value) is str
        )]
        if not top:
            raise Unrepresented(f"Missing insertion point in {path}")
        after_standard = next((node for node in top if not (
            isinstance(node, ast.Import) or isinstance(node, ast.ImportFrom) and node.level == 0
        )), top[0])
        import_line = min([
            after_standard.lineno,
            *(decorator.lineno for decorator in getattr(after_standard, "decorator_list", ())),
        ]) - 1
        additions[import_line] = [f"from quorune.native_rules import translated_wire as {global_alias}\n", "\n"]
        lines = baseline.splitlines(keepends=True)
        for model in models:
            method = next(node for node in model.node.body if isinstance(node, ast.FunctionDef) and node.name == "to_dict")
            original = method.body[1:] if ast.get_docstring(method, clean=False) is not None else method.body
            first = original[0]
            inline = first.lineno == method.lineno
            if not inline and first.col_offset != 8:
                raise Unrepresented(f"Cannot insert a multiline adapter into {path}:{method.lineno}")
            indent = " " * 8
            exported = export_name(model.node.name)
            body = [
                f"{indent}if type(self) is {model.node.name}:\n",
                f'{indent}    native = {global_alias}("{exported}", self)\n',
                f"{indent}    if native is not None:\n",
                f"{indent}        return native\n",
            ]
            verify_adapter_route(model.node.name, body, global_alias)
            if inline:
                line = lines[first.lineno - 1].encode("utf-8")
                head, tail = line[:first.col_offset].decode("utf-8"), line[first.col_offset:].decode("utf-8")
                replacements[first.lineno - 1] = [head.rstrip() + "\n", *body, indent + tail]
            else:
                additions[first.lineno - 1] = body
        edited = list(lines)
        for line in sorted(additions.keys() | replacements.keys(), reverse=True):
            if line in replacements:
                edited[line:line + 1] = replacements[line]
            if line in additions:
                edited[line:line] = additions[line]
        ast.parse("".join(edited), filename=path)
        patches.extend(unified_diff(lines, edited, fromfile="a/" + path, tofile="b/" + path))
    output.write_text("".join(patches), encoding="utf-8", newline="\n")


def automatic_selection(present, serializers, selected, limit, prefixes):
    choices = list(selected)
    used_exports = {export_name(name.rsplit(":", 1)[-1]) for name in choices}
    added = 0
    for key, model in sorted(present.items(), key=lambda item: (item[1].module.path, item[1].node.lineno)):
        if added >= limit:
            break
        path = model.module.path
        exact = f"{path}:{model.node.name}"
        export = export_name(model.node.name)
        if (not any(path.startswith(prefix) for prefix in prefixes) or key not in serializers
                or serializers[key][1] or export in used_exports or exact in choices or not python_wire_is_exact(model)):
            continue
        try:
            for _, kind in model.fields:
                python_field(kind, "source")
            wire_tests(model, rust_module(key[0]))
        except (Unrepresented, ValueError):
            continue
        choices.append(exact)
        used_exports.add(export)
        added += 1
    return choices


def native_proof_inputs(present, selected):
    paths = {f"{model.module.path}:{model.node.name}": model for model in present.values()}
    return [
        {
            "model": exact,
            "export": export_name(paths[exact].node.name),
            "rows": [
                {name: model_samples(kind)[index][0] for name, kind in paths[exact].fields}
                for index in range(3)
            ],
        }
        for exact in selected
    ]


def build_models(repo, revision, output, selection=(), binding=None, adapter_patch=None, already_wired=(),
                 auto_bind=0, owner_prefix=()):
    commit = subprocess.check_output(("git", "-C", str(repo), "rev-parse", revision + "^{commit}")).decode().strip()
    modules = dict(load_modules(repo, commit))
    models = {(owner, node.name): Model((owner, node.name), node, module)
              for owner, module in modules.items() for node in module.tree.body if is_dataclass(node)}
    enums = {(owner, node.name): members for owner, module in modules.items() for node in module.tree.body
             if (members := enum_values(node)) is not None}
    unsupported = {}
    for key, model in models.items():
        try:
            model.fields = fields_for(model, models, enums)
        except (Unrepresented, SyntaxError) as exc:
            unsupported[key] = str(exc)
    graph = {key: set().union(*(kind.references for _, kind in model.fields)) for key, model in models.items()}
    graph.update({key: set() for key in enums})
    while True:
        dependency_gaps = {
            key: "unrepresented dependency:" + ".".join(sorted(deps & unsupported.keys())[0])
            for key, deps in graph.items() if key not in unsupported and deps & unsupported.keys()
        }
        if not dependency_gaps:
            break
        unsupported.update(dependency_gaps)
    present = {key: model for key, model in models.items() if key not in unsupported}
    serializers, wire_missing = {}, {}
    validators, validation_missing = {}, {}
    decoders, decoding_missing = {}, {}
    for key, model in present.items():
        try:
            serializers[key] = compile_wire(model)
        except (Unrepresented, ValueError) as exc:
            wire_missing[key] = str(exc)
        try:
            validators[key] = compile_validation(model)
        except (UnsupportedValidation, ValueError) as exc:
            validation_missing[key] = str(exc)
        try:
            decoders[key] = compile_decoder(model, validators.get(key))
        except (UnsupportedDecoder, ValueError) as exc:
            decoding_missing[key] = str(exc)
    while True:
        gaps = {key: "wire child requires a serializer" for key, (_, deps, _) in serializers.items()
                if deps - serializers.keys()}
        if not gaps:
            break
        for key in gaps:
            serializers.pop(key)
        wire_missing.update(gaps)
    emitted = []
    source_regions = []
    proofs = []
    output.mkdir(parents=True, exist_ok=True)
    crate = output / "src"
    crate.mkdir(exist_ok=True)
    contents = [
        "// Generated from the exact source tree. Preserve the reviewed Python wire contracts.",
        WIRE_SUPPORT, VALIDATION_SUPPORT, DECODING_SUPPORT, whitespace_support(),
    ]
    for module in sorted({key[0] for key in present.keys() | enums.keys()}):
        contents.append(f"pub mod {rust_module(module)} {{")
        if any(key[0] == module for key in serializers.keys() | enums.keys()):
            contents.append("    #[allow(unused_imports)] use super::{ToWire, WireValue};")
        for key, members in sorted(enums.items()):
            if key[0] != module:
                continue
            contents.append("    #[allow(non_camel_case_types)]")
            contents.append("    #[derive(Debug, Clone, Copy, PartialEq, Eq)]")
            contents.append(f"    pub enum {key[1]} {{")
            contents.extend(f"        {name}," for name, _ in members)
            contents.extend(("    }", f"    impl ToWire for {key[1]} {{",
                             "        fn wire(&self) -> WireValue {", "            match self {"))
            contents.extend(f"                Self::{name} => {expected_wire(value)}," for name, value in members)
            contents.extend(("            }", "        }", "    }"))
            names = {name for name, _ in members}
            owner = modules[module]
            declaration = next(node for node in owner.tree.body
                               if isinstance(node, ast.ClassDef) and node.name == key[1])
            for statement in declaration.body:
                if (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                        and isinstance(statement.targets[0], ast.Name) and statement.targets[0].id in names):
                    source_regions.append({"path": owner.path, "begin": statement.lineno,
                                           "end": statement.end_lineno, "kind": "enum_member"})
        for key, model in sorted(present.items()):
            if key[0] != module:
                continue
            contents.append(f"    /// Original type: {model.module.path}:{model.node.lineno}.")
            contents.append("    #[derive(Debug, Clone, PartialEq)]")
            contents.append(f"    pub struct {key[1]} {{")
            for name, kind in model.fields:
                contents.append(f"        pub r#{name}: {rust_type(kind, key, graph)},")
            contents.append("    }")
            fields = {name for name, _ in model.fields}
            for statement in model.node.body:
                # The type declaration does not reproduce Python's execution of a field default.
                if (isinstance(statement, ast.AnnAssign) and statement.value is None
                        and isinstance(statement.target, ast.Name) and statement.target.id in fields):
                    source_regions.append({"path": model.module.path, "begin": statement.lineno,
                                           "end": statement.end_lineno, "kind": "required_model_field"})
            if key in serializers:
                contents.extend(serializers[key][0])
                implementation = serializers[key][2]
                wire_method = next((node for node in model.node.body
                                    if isinstance(node, ast.FunctionDef) and node.lineno == implementation), None)
                if wire_method is not None:
                    source_regions.append({"path": model.module.path, "begin": wire_method.lineno,
                                           "end": wire_method.end_lineno, "kind": "wire_serializer"})
            validated = 0
            if key in validators:
                contents.extend(validators[key][0])
                method = validators[key][1]
                source_regions.append({"path": model.module.path, "begin": method.lineno,
                                       "end": method.end_lineno, "kind": "model_validator"})
                try:
                    verification = verification_cases(model, rust_module(module), validators[key], model_samples)
                except (Unrepresented, UnsupportedValidation, ValueError):
                    pass
                else:
                    validated = 3
                    proofs.extend(verification)
            decoded = 0
            if key in decoders:
                contents.extend(decoders[key][0])
                method = decoders[key][1]
                source_regions.append({"path": model.module.path, "begin": method.lineno,
                                       "end": method.end_lineno, "kind": "wire_decoder"})
                try:
                    verification = decoder_tests(model, rust_module(module), decoders[key], validators.get(key),
                                                 model_samples, expected_wire)
                except (Unrepresented, UnsupportedDecoder, ValueError):
                    pass
                else:
                    decoded = 5
                    proofs.extend(verification)
            measured = 0
            if key in serializers and not serializers[key][1]:
                try:
                    comparisons = wire_tests(model, rust_module(module))
                except (Unrepresented, ValueError):
                    pass
                else:
                    measured = 3
                    proofs.extend(comparisons)
            emitted.append({"owner": model.module.path, "class": model.node.name, "line": model.node.lineno,
                            "blob": model.module.blob, "fields": len(model.fields),
                            "wire_serialization": serializers[key][2] if key in serializers else None,
                            "wire_differential_examples": measured,
                            "validation": validators[key][1].lineno if key in validators else None,
                            "validation_differential_examples": validated,
                            "unrepresented_validation": validation_missing.get(key),
                            "decoding": decoders[key][1].lineno if key in decoders else None,
                            "decoding_differential_examples": decoded,
                            "unrepresented_decoding": decoding_missing.get(key),
                            "unrepresented_wire": wire_missing.get(key),
                            "python_methods": [part.name for part in model.node.body if isinstance(part, ast.FunctionDef)]})
        contents.append("}")
    if proofs:
        contents.extend(("#[cfg(test)]\nmod tests {\n    use super::*;", *proofs, "}"))
    wire = "\n".join((*contents, ""))
    (crate / "lib.rs").write_text(wire, encoding="utf-8")
    (output / "Cargo.toml").write_text(
        '[package]\nname = "quorune-automatic-model-audit"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n',
        encoding="ascii",
    )
    report = {"source_commit": commit, "output_sha256": sha256(wire.encode()).hexdigest(),
              "emitted": emitted, "source_regions": source_regions, "unsupported_reasons": dict(Counter(unsupported.values())),
              "enum_count": len(enums), "wire_serialization_count": len(serializers),
              "validation_count": len(validators), "unrepresented_validation_reasons": dict(Counter(validation_missing.values())),
              "decoding_count": len(decoders), "unrepresented_decoding_reasons": dict(Counter(decoding_missing.values())),
              "unrepresented_wire_reasons": dict(Counter(wire_missing.values())),
              "unsupported": [{"model": ".".join(key), "reason": value} for key, value in sorted(unsupported.items())]}
    (output / "model-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if binding is not None:
        if auto_bind:
            selection = automatic_selection(present, serializers, selection, auto_bind, owner_prefix)
        emit_wire_bindings(present, serializers, graph, selection, binding)
        if adapter_patch is not None:
            emit_adapter_patch(repo, present, selection, frozenset(already_wired), adapter_patch)
        report["selected_for_native_binding"] = list(selection)
        proof = native_proof_inputs(present, selection)
        (output / "native-wire-examples.json").write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8")
        (output / "model-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{len(emitted)} portable field models with {sum(row['fields'] for row in emitted)} fields and "
          f"{len(serializers)} generated wire serializers, {sum(row['wire_differential_examples'] for row in emitted)} "
          f"differential inputs and {len(enums)} compiled enums; {len(validators)} validators with "
          f"{sum(row['validation_differential_examples'] for row in emitted)} validation comparisons and "
          f"{len(decoders)} decoders with {sum(row['decoding_differential_examples'] for row in emitted)} comparisons; "
          f"{len(unsupported)} models need additional type mappings")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--binding", type=Path, help="Emit native Python bindings for selected wire models")
    parser.add_argument("--select", action="append", default=[], help="Select a path:Class native wire export")
    parser.add_argument("--adapter-patch", type=Path, help="Write a reviewable patch for the selected Python callers")
    parser.add_argument("--already-wired", action="append", default=[], help="Exclude an existing injection from the patch")
    parser.add_argument("--auto-bind", type=int, default=0, help="Select up to this many independently testable wire codecs")
    parser.add_argument("--owner-prefix", action="append", default=[], help="Restrict automatic selection to this source prefix")
    args = parser.parse_args()
    if bool(args.binding) != bool(args.select or args.auto_bind):
        parser.error("--binding needs --select or --auto-bind")
    if args.auto_bind < 0 or bool(args.auto_bind) != bool(args.owner_prefix):
        parser.error("Automatic batches need a positive --auto-bind and an --owner-prefix")
    if (args.adapter_patch or args.already_wired) and not args.binding:
        parser.error("Adapter patch options require --binding")
    if set(args.already_wired) - set(args.select):
        parser.error("--already-wired applies only to a selected model")
    build_models(args.repo, args.revision, args.output, args.select, args.binding, args.adapter_patch,
                 args.already_wired, args.auto_bind, args.owner_prefix)
