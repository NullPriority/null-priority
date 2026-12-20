"""Generate selected positive-path Python adapters for Rust wire decoders."""
import argparse
import ast
from difflib import unified_diff
from itertools import islice, product
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from batch_models import (
    Model, Unrepresented, enum_values, export_name, fields_for, is_dataclass,
    load_modules, model_samples, python_field, rust_type,
)
from decoders import DECODING_SUPPORT, UnsupportedDecoder, compile_decoder, reference_function
from validators import VALIDATION_SUPPORT, UnsupportedValidation, compile_validation, whitespace_support


PYTHON_INPUT = """
    fn atom(value: &Bound<'_, PyAny>) -> Option<WireValue> {
        if value.is_none() {
            return Some(WireValue::Null);
        }
        if let Ok(value) = value.cast_exact::<PyBool>() {
            return value.extract().ok().map(WireValue::Boolean);
        }
        if let Ok(value) = value.cast_exact::<PyInt>() {
            return value.extract().ok().map(WireValue::Integer);
        }
        if let Ok(value) = value.cast_exact::<PyFloat>() {
            return value.extract().ok().map(WireValue::Float);
        }
        value.cast_exact::<PyString>().ok()?.to_str().ok().map(|value| WireValue::Text(value.to_owned()))
    }
    fn exact_mapping_dict<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        if let Ok(dict) = value.cast_exact::<PyDict>() {
            return Some(dict.clone());
        }
        let py = value.py();
        let frozen_mod = py.import(pyo3::intern!(py, "quorune.replacement.immutable")).ok()?;
        let frozen_cls = frozen_mod.getattr(pyo3::intern!(py, "FrozenMap")).ok()?;
        if value.get_type().as_any().is(&frozen_cls) {
            let lookup = value.getattr(pyo3::intern!(py, "_lookup")).ok()?;
            return lookup.cast_exact::<PyDict>().ok().cloned();
        }
        None
    }
    fn object(value: &Bound<'_, PyAny>) -> Option<WireValue> {
        let object = exact_mapping_dict(value)?;
        if object.len() > 128 {
            return None;
        }
        let mut values = Vec::with_capacity(object.len());
        for (key, item) in object.iter() {
            values.push((key.cast_exact::<PyString>().ok()?.to_str().ok()?.to_owned(), atom(&item)?));
        }
        Some(WireValue::Object(values))
    }
"""

EXACT_MAPPING = """
    fn exact_mapping_dict<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        if let Ok(dict) = value.cast_exact::<PyDict>() {
            return Some(dict.clone());
        }
        let py = value.py();
        let frozen_mod = py.import(pyo3::intern!(py, "quorune.replacement.immutable")).ok()?;
        let frozen_cls = frozen_mod.getattr(pyo3::intern!(py, "FrozenMap")).ok()?;
        if value.get_type().as_any().is(&frozen_cls) {
            let lookup = value.getattr(pyo3::intern!(py, "_lookup")).ok()?;
            return lookup.cast_exact::<PyDict>().ok().cloned();
        }
        None
    }
"""

DIRECT_INPUT = EXACT_MAPPING + """
    fn optional<T>(value: &Bound<'_, PyAny>, read: impl FnOnce(&Bound<'_, PyAny>) -> Option<T>) -> Option<Option<T>> {
        if value.is_none() { Some(None) } else { read(value).map(Some) }
    }
"""

DIRECT_SEQUENCE = """
    fn sequence<T>(value: &Bound<'_, PyAny>, read: impl Fn(&Bound<'_, PyAny>) -> Option<T>) -> Option<Vec<T>> {
        if let Ok(values) = value.cast_exact::<PyTuple>() {
            return values.iter().map(|item| read(&item)).collect();
        }
        value.cast_exact::<PyList>().ok()?.iter().map(|item| read(&item)).collect()
    }
    fn tuple_field<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyAny>> {
        if value.is_exact_instance_of::<PyTuple>() {
            return Some(value.clone());
        }
        let items = value.cast_exact::<PyList>().ok()?;
        PyTuple::new(value.py(), items.iter()).ok().map(Bound::into_any)
    }
    fn list_field<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyAny>> {
        if let Ok(items) = value.cast_exact::<PyTuple>() {
            return PyList::new(value.py(), items.iter()).ok().map(Bound::into_any);
        }
        let items = value.cast_exact::<PyList>().ok()?;
        PyList::new(value.py(), items.iter()).ok().map(Bound::into_any)
    }
"""


def supported_bridge(kind, direct):
    if kind.name == "Option" or kind.name == "Vec" and direct:
        return supported_bridge(kind.args[0], direct)
    return kind.name in {"bool", "i64", "f64", "String"}


def representative_input(model, decoder, validator):
    _, _, mapping, _ = decoder
    samples = {field: [value for value, _ in model_samples(kind)] for field, kind in model.fields}
    if validator is None:
        return {wire: samples[field][1] for field, wire in mapping.items()}
    _, method, kinds = validator
    errors = {kind: type(kind, (ValueError,), {}) for kind in kinds}
    namespace = {
        "__builtins__": {"len": len, "type": type, "int": int, "bool": bool, "str": str, "float": float},
        **errors,
    }
    validate = reference_function(method, "validate", namespace)
    def scalar_values(node):
        if isinstance(node, ast.Constant) and type(node.value) in {bool, int, str, float}:
            return [node.value]
        if isinstance(node, (ast.Set, ast.Tuple, ast.List)):
            return [value for item in node.elts for value in scalar_values(item)]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return [-value for value in scalar_values(node.operand) if type(value) in {int, float}]
        return []

    for node in ast.walk(method):
        if (not isinstance(node, ast.Compare) or not isinstance(node.left, ast.Attribute)
                or not isinstance(node.left.value, ast.Name) or node.left.value.id != "self"
                or node.left.attr not in samples or len(node.comparators) != 1):
            continue
        examples = samples[node.left.attr]
        permitted = {type(value) for value in examples}
        for boundary in scalar_values(node.comparators[0]):
            if type(boundary) not in permitted:
                continue
            if boundary not in examples:
                examples.append(boundary)
            if type(boundary) is int:
                examples.extend(value for value in (boundary - 1, boundary + 1) if value not in examples)
    order = tuple(samples)
    for row in islice(product(*(samples[name] for name in order)), 2048):
        values = dict(zip(order, row))
        try:
            validate(SimpleNamespace(**values))
        except ValueError:
            continue
        return {wire: values[field] for field, wire in mapping.items()}
    raise Unrepresented(f"Could not generate a valid decoder witness for {model.node.name}")


def emit_python_patch(repo, candidates, output):
    by_path = {}
    for model, decoder, _, export in candidates:
        by_path.setdefault(model.module.path, []).append((model, decoder[1], export))
    patches = []
    for path, group in sorted(by_path.items()):
        baseline = (repo / path).read_text(encoding="utf-8")
        tree = ast.parse(baseline, filename=path)
        imports = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
        if not imports:
            raise ValueError(f"Cannot insert a decoder import in {path}")
        bridge_import = any(
            isinstance(node, ast.ImportFrom) and node.module == "quorune.native_rules" and node.level == 0
            and any(alias.name == "translated_wire" and alias.asname == "_generated_decode" for alias in node.names)
            for node in imports
        )
        if not bridge_import and any(isinstance(node, ast.Name) and node.id == "_generated_decode"
                                     for node in ast.walk(tree)):
            raise ValueError(f"Decoder bridge name already has a different owner in {path}")
        edited = baseline.splitlines(keepends=True)
        positions = {} if bridge_import else {max(node.end_lineno for node in imports): [
            "from quorune.native_rules import translated_wire as _generated_decode\n", "\n",
        ]}
        for model, method, export in group:
            current, = [
                member for node in tree.body if isinstance(node, ast.ClassDef) and node.name == model.node.name
                for member in node.body if isinstance(member, ast.FunctionDef) and member.name == method.name
            ]
            if ast.dump(current, include_attributes=False) != ast.dump(method, include_attributes=False):
                raise ValueError(f"The current decoder has diverged from its source at {path}:{current.lineno}")
            first = current.body[1] if ast.get_docstring(current, clean=False) is not None else current.body[0]
            if first.lineno <= current.lineno or first.col_offset != 8:
                raise ValueError(f"Cannot insert a decoder bridge at {path}:{current.lineno}")
            arg = method.args.args[1].arg
            positions[first.lineno - 1] = [
                f"        if cls is {model.node.name}:\n",
                f'            native = _generated_decode("{export}", {arg})\n',
                "            if native is not None:\n",
                "                return cls(**native)\n",
            ]
        for index, lines in sorted(positions.items(), reverse=True):
            edited[index:index] = lines
        ast.parse("".join(edited), filename=path)
        patches.extend(unified_diff(baseline.splitlines(keepends=True), edited, fromfile="a/" + path, tofile="b/" + path))
    output.write_text("".join(patches), encoding="utf-8", newline="\n")


def collection_coercions(model, method):
    call = method.body[-1].value
    names = [name for name, _ in model.fields]
    if len(call.keywords) == 1 and call.keywords[0].arg is None:
        return {}
    values = [*zip(names, call.args), *((keyword.arg, keyword.value) for keyword in call.keywords)]
    return {key: value.func.id for key, value in values
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in {"list", "tuple"}}


def direct_decoder(model, decoder, validator, export, domain):
    fields = dict(model.fields)
    mapping = decoder[2]
    raw = [f"        let raw_{name} = object.get_item({json.dumps(wire)}).ok()??;"
           for name, wire in mapping.items()]
    projected = [
        f"            r#{name}: {python_field(fields[name], f'&raw_{name}')}?,"
        for name in mapping
    ]
    validation = [
        f"        let model = {domain}::{model.node.name} {{", *projected, "        };",
        "        model.validate().ok()?;",
    ] if validator else [
        f"        {python_field(fields[name], f'&raw_{name}')}?;" for name in mapping
    ]
    coercions = collection_coercions(model, decoder[1])
    result = [
        f"        fields.set_item({json.dumps(name)}, "
        f"{coercions[name]}_field(&raw_{name})?).ok()?;" if name in coercions
        else f"        fields.set_item({json.dumps(name)}, raw_{name}).ok()?;"
        for name in fields
    ]
    return [
        "    #[pyfunction]",
        f"    pub fn {export}<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {{",
        "        let object = exact_mapping_dict(value)?;",
        f"        if object.len() != {len(mapping)} || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {{",
        "            return None;",
        "        }",
        *raw, *validation, "        let fields = PyDict::new(value.py());",
        *result,
        "        Some(fields)",
        "    }",
    ]


def emit_rust(candidates, output, direct=False):
    lines = [
        "// Generated by batch_decoders.py from pinned Python wire constructors.",
        "use crate::generated_wire::WireValue;",
        VALIDATION_SUPPORT, DECODING_SUPPORT, whitespace_support(),
    ]
    kinds = {kind for model, _, _, _ in candidates for _, kind in model.fields}
    names = {"bool": "PyBool", "f64": "PyFloat", "i64": "PyInt", "String": "PyString"}
    def nested(kind):
        return {kind.name, *(item for child in kind.args for item in nested(child))}

    used = {name for kind in kinds for name in nested(kind)}
    imports = ["PyDict", "PyString", *(names[kind] for kind in used if kind in names)] if direct else [
        "PyBool", "PyDict", "PyFloat", "PyInt", "PyString",
    ]
    input_reader = (DIRECT_INPUT if "Option" in used else EXACT_MAPPING) if direct else ""
    if direct and "Vec" in used:
        imports.extend(("PyList", "PyTuple"))
        input_reader += DIRECT_SEQUENCE
    python = [
        '#[cfg(feature = "python")]', "pub mod python {", "    use super::*;", "    use pyo3::prelude::*;",
        "    use pyo3::types::{" + ", ".join(sorted(set(imports))) + "};", input_reader if direct else PYTHON_INPUT,
    ]
    registrations, samples = [], []
    for model, decoder, validator, export in candidates:
        domain = export + "_model"
        class_name = model.node.name
        lines.extend((f"pub mod {domain} {{", f"    // {model.module.path} blob {model.module.blob}",
                      "    #[derive(Debug, Clone, PartialEq)]", f"    pub struct {class_name} {{"))
        lines.extend(f"        pub r#{name}: {rust_type(kind, model.key, {model.key: set()})},"
                     for name, kind in model.fields)
        lines.extend(("    }", *decoder[0]))
        if validator:
            lines.extend(validator[0])
        lines.append("}")
        bridge = direct_decoder(model, decoder, validator, export, domain) if direct else (
            "    #[pyfunction]",
            f"    pub fn {export}<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {{",
            f"        let model = {domain}::{class_name}::from_wire(&object(value)?).ok()?;",
            "        let fields = PyDict::new(value.py());",
            *(f"        fields.set_item({json.dumps(name)}, model.r#{name}).ok()?;" for name, _ in model.fields),
            "        Some(fields)",
            "    }",
        )
        python.extend(bridge)
        registrations.append(f"        module.add_function(wrap_pyfunction!({export}, module)?)?;")
        examples = representative_input(model, decoder, validator)
        samples.append({"owner": model.module.path, "class": class_name, "export": export, "sample": examples})
    lines.extend((*python, "    pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {",
                  *registrations, "        Ok(())", "    }", "}", ""))
    output.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return samples


def generate(repo, revision, selected, output, bindings_only=False, direct=False,
             auto_select=0, owner_prefix=(), excluded=(), defer_validation=False):
    modules = dict(load_modules(repo, revision))
    models = {(owner, node.name): Model((owner, node.name), node, module)
              for owner, module in modules.items() for node in module.tree.body if is_dataclass(node)}
    enums = {(owner, node.name): members for owner, module in modules.items() for node in module.tree.body
             if (members := enum_values(node)) is not None}
    paths = {f"{model.module.path}:{model.node.name}": model for model in models.values()}
    def candidate(name):
        model = paths[name]
        model.fields = fields_for(model, models, enums)
        if any(not supported_bridge(kind, direct) for _, kind in model.fields):
            raise Unrepresented(f"The decoder needs a wider Python binding for {name}")
        try:
            validator = compile_validation(model)
        except UnsupportedValidation:
            validator = None
        # The application still constructs the original Python class at this
        # boundary, which runs any unrepresented field invariants.
        decoder = compile_decoder(model, validator, defer_validation=defer_validation)
        export = export_name(model.node.name).replace("wire_", "decode_", 1)
        return model, decoder, validator, export

    candidates = [candidate(name) for name in selected]
    seen = set(selected) | set(excluded)
    exports = {entry[3] for entry in candidates}
    found = 0
    if auto_select:
        for name in sorted(paths):
            if name in seen or not any(name.startswith(prefix) for prefix in owner_prefix):
                continue
            try:
                entry = candidate(name)
                representative_input(*entry[:3])
            except (Unrepresented, UnsupportedDecoder, UnsupportedValidation, ValueError):
                continue
            if entry[3] in exports:
                continue
            candidates.append(entry)
            exports.add(entry[3])
            found += 1
            if found == auto_select:
                break
    if not candidates:
        raise ValueError("No native decoder could represent the requested scope")
    if len({entry[3] for entry in candidates}) != len(candidates):
        raise ValueError("The selected decoder exports must be distinct")
    output.mkdir(parents=True, exist_ok=True)
    if not bindings_only:
        emit_python_patch(repo, candidates, output / "decoders.patch")
    samples = emit_rust(candidates, output / "generated_decoders.rs", direct)
    (output / "decoding-examples.json").write_text(json.dumps(samples, indent=2), encoding="utf-8")
    print(f"Generated {len(candidates)} native decoders and Python adapters")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--select", action="append", default=[])
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--auto-select", type=int, default=0)
    parser.add_argument("--owner-prefix", action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bindings-only", action="store_true", help="Regenerate Rust without rewriting applied adapters")
    parser.add_argument("--direct-fields", action="store_true", help="Test a decoder that validates original Python fields")
    parser.add_argument("--allow-python-validation", action="store_true",
                        help="Translate closed field extraction when post-init validation stays with its Python owner")
    args = parser.parse_args()
    if args.auto_select < 0 or bool(args.auto_select) != bool(args.owner_prefix) or not (args.select or args.auto_select):
        parser.error("select exact models or supply a positive --auto-select with an --owner-prefix")
    if args.allow_python_validation and not args.direct_fields:
        parser.error("--allow-python-validation requires --direct-fields")
    generate(args.repo, args.revision, args.select, args.output, args.bindings_only, args.direct_fields,
             args.auto_select, args.owner_prefix, args.exclude, args.allow_python_validation)
