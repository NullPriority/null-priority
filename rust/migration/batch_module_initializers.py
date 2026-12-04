"""Generate Rust candidates for Python module initialization and bindings."""
import argparse
import ast
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import tokenize

from batch_object_functions import Lower, SUPPORT, Unsupported, function_scopes, own_scope, rust_string, write_sharded_crate
from migration_inventory import git, group, read_blob


MODULE_SUPPORT = r"""
fn import_module_name<'py>(
    globals: &Bound<'py, PyDict>,
    namespace: &Bound<'py, PyAny>,
    builtins: &Bound<'py, PyDict>,
    name: &str,
    from: Option<&[&str]>,
    level: usize,
) -> PyResult<Bound<'py, PyAny>> {
    let import = builtins.get_item("__import__")?.ok_or_else(|| {
        pyo3::exceptions::PyImportError::new_err("__import__ not found")
    })?;
    let py = globals.py();
    let names = match from {
        Some(names) => PyTuple::new(py, names.iter().copied())?.into_any(),
        None => py.None().into_bound(py),
    };
    import.call1((name, globals, namespace, names, level))
}

fn imported_member<'py>(module: &Bound<'py, PyAny>, member: &str) -> PyResult<Bound<'py, PyAny>> {
    let py = module.py();
    match module.getattr(member) {
        Err(error) if error.is_instance_of::<PyAttributeError>(py) => {
            let qualified = module.getattr("__name__")?.extract::<String>()?;
            let modules = py.import("sys")?.getattr("modules")?.cast_into::<PyDict>()?;
            if let Some(value) = modules.get_item(format!("{qualified}.{member}"))? {
                return Ok(value);
            }
            let location = module.getattr("__file__").ok().and_then(|file| file.extract::<String>().ok());
            let description = location.as_deref().unwrap_or("unknown location");
            let failure = pyo3::exceptions::PyImportError::new_err(
                format!("cannot import name '{member}' from '{qualified}' ({description})"),
            );
            failure.value(py).setattr("name", qualified)?;
            failure.value(py).setattr("path", location)?;
            Err(failure)
        }
        result => result,
    }
}

fn lookup_class_name<'py>(
    namespace: &Bound<'py, PyAny>, globals: &Bound<'py, PyDict>, builtins: &Bound<'py, PyDict>, name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    match namespace.get_item(name) {
        Err(error) if error.is_instance_of::<pyo3::exceptions::PyKeyError>(namespace.py()) => lookup(globals, builtins, name),
        result => result,
    }
}

fn mark_namespace_annotations(namespace: &Bound<'_, PyAny>) -> PyResult<()> {
    match namespace.get_item("__annotations__") {
        Ok(_) => Ok(()),
        Err(error) if error.is_instance_of::<pyo3::exceptions::PyKeyError>(namespace.py()) => {
            namespace.set_item("__annotations__", PyDict::new(namespace.py()))
        }
        Err(error) => Err(error),
    }
}

fn module_docstrings_enabled() -> bool {
    // The pinned Python process determines docstring stripping at startup.
    unsafe { pyo3::ffi::Py_OptimizeFlag < 2 }
}
"""


class ModuleLower(Lower):
    """Store ordinary names in the module and comprehension targets in their own scope."""

    def __init__(self, postponed_annotations, class_name=None, scopes=None):
        super().__init__(ast.Module(body=[]), (), scopes=scopes, postponed_annotations=postponed_annotations)
        self.class_name = class_name

    def name(self, identifier):
        if self.class_name and identifier.startswith("__") and not identifier.endswith("__"):
            class_name = self.class_name.lstrip("_")
            if class_name:
                identifier = f"_{class_name}{identifier}"
        return rust_string(identifier)

    def bind(self, target, value, bound, pad, inside_generator=False, retain=False, lexical=False):
        if isinstance(target, ast.Name) and not lexical:
            return [f"{pad}namespace.set_item({self.name(target.id)}, {value})?;"]
        if self.class_name and isinstance(target, ast.Attribute):
            receiver = self.expression(target.value, bound)
            return [f"{pad}{{ let assigned = {value}; ({receiver}).setattr({self.name(target.attr)}, assigned)?; }}"]
        return super().bind(target, value, bound, pad, inside_generator, retain, lexical)

    def expression(self, node, bound):
        if isinstance(node, ast.Lambda):
            name = f"{self.class_name}.<lambda>" if self.class_name else "<lambda>"
            return self.generated_callable(node, bound, name)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in {"globals", "locals", "vars"} and not node.args and not node.keywords):
            target = self.expression(node.func, bound)
            mapping = "globals.as_any()" if node.func.id == "globals" or not self.class_name else "namespace"
            return (f"{{ let target = {target}; if standard_frame_builtin(&target, {rust_string(node.func.id)})? "
                    f"{{ {mapping}.clone() }} else {{ target.call0()? }} }}")
        if self.class_name:
            if isinstance(node, ast.Name) and node.id not in bound:
                name = self.name(node.id)
                if self.comprehension_names:
                    return f"lookup(globals, builtins, {name})?"
                return f"lookup_class_name(namespace, globals, builtins, {name})?"
            if isinstance(node, ast.Attribute):
                return f"({self.expression(node.value, bound)}).getattr({self.name(node.attr)})?"
        if isinstance(node, ast.NamedExpr):
            assigned = self.expression(node.value, bound)
            return f"{{ let assigned = {assigned}; namespace.set_item({self.name(node.target.id)}, &assigned)?; assigned }}"
        return super().expression(node, bound)

    def import_statement(self, node, pad):
        code = []
        if isinstance(node, ast.Import):
            for alias in node.names:
                root, *members = alias.name.split(".")
                name = rust_string(alias.name)
                code.append(f"{pad}let imported = import_module_name(globals, namespace, builtins, {name}, None, 0)?;")
                if alias.asname:
                    for member in members:
                        code.append(f"{pad}let imported = imported_member(&imported, {rust_string(member)})?;")
                code.append(f"{pad}namespace.set_item({self.name(alias.asname or root)}, imported)?;")
            return code
        if any(alias.name == "*" for alias in node.names):
            raise Unsupported("module star import")
        name = rust_string(node.module or "")
        members = ", ".join(rust_string(alias.name) for alias in node.names)
        code.append(f"{pad}let imported = import_module_name(globals, namespace, builtins, {name}, Some(&[{members}]), {node.level})?;")
        for alias in node.names:
            member = rust_string(alias.name)
            key = self.name(alias.asname or alias.name)
            code.append(f"{pad}namespace.set_item({key}, imported_member(&imported, {member})?)?;")
        return code

    def annotation_statement(self, node, bound, pad):
        if not node.simple or not isinstance(node.target, ast.Name):
            raise Unsupported("module annotation on a dynamic target")
        key = self.name(node.target.id)
        code = self.bind(node.target, self.expression(node.value, bound), bound, pad) if node.value is not None else []
        annotation = (
            f"PyString::new(py, {rust_string(ast.unparse(node.annotation))}).into_any()"
            if self.postponed_annotations else self.expression(node.annotation, bound)
        )
        lookup = ('lookup_class_name(namespace, globals, builtins, "__annotations__")' if self.class_name
                  else 'lookup(globals, builtins, "__annotations__")')
        code.extend((f"{pad}let annotation = {annotation};", f"{pad}{lookup}?.set_item({key}, annotation)?;"))
        return code

    def class_assembly(self, declaration):
        if (declaration.type_params or any(isinstance(base, ast.Starred) for base in declaration.bases)
                or any(keyword.arg is None for keyword in declaration.keywords)):
            raise Unsupported("class type parameters or expanded class arguments")
        code = [f"    let decorator_{i} = {self.expression(decorator, set())};"
                for i, decorator in enumerate(declaration.decorator_list)]
        code.append('    let build_class = builtins.get_item("__build_class__")?.ok_or_else(|| '
                    'PyNameError::new_err("__build_class__ not found"))?;')
        values = ["class_body.clone()", f"PyString::new(py, {rust_string(declaration.name)}).into_any()"]
        values.extend(self.expression(base, set()) for base in declaration.bases)
        code.append(f"    let arguments = PyTuple::new(py, [{', '.join(values)}])?;")
        if declaration.keywords:
            code.append("    let keywords = PyDict::new(py);")
            code.extend(f"    keywords.set_item({rust_string(keyword.arg)}, {self.expression(keyword.value, set())})?;"
                        for keyword in declaration.keywords)
            code.append("    let mut installed = build_class.call(arguments, Some(&keywords))?;")
        else:
            code.append("    let mut installed = build_class.call1(arguments)?;")
        code.extend(f"    installed = decorator_{i}.call1((installed,))?;"
                    for i in reversed(range(len(declaration.decorator_list))))
        code.append(f"    namespace.set_item({self.name(declaration.name)}, installed)?;")
        return code

    def function_assembly(self, declaration):
        if declaration.type_params:
            raise Unsupported("generic function declaration")
        args = declaration.args
        code = [f"    let decorator_{i} = {self.expression(decorator, set())};"
                for i, decorator in enumerate(declaration.decorator_list)]
        positional = ", ".join(self.expression(value, set()) for value in args.defaults)
        code.append(f"    let defaults = PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([{positional}]))?;")
        code.append("    let keyword_defaults = PyDict::new(py);")
        for argument, value in zip(args.kwonlyargs, args.kw_defaults, strict=True):
            if value is not None:
                code.append(f"    keyword_defaults.set_item({rust_string(argument.arg)}, {self.expression(value, set())})?;")
        arguments = (*args.posonlyargs, *args.args, args.vararg, *args.kwonlyargs, args.kwarg)
        annotations = [(arg.arg, arg.annotation) for arg in arguments if arg and arg.annotation is not None]
        if declaration.returns is not None:
            annotations.append(("return", declaration.returns))
        code.append("    let annotations = PyDict::new(py);")
        for key, annotation in annotations:
            value = (f"PyString::new(py, {rust_string(ast.unparse(annotation))})" if self.postponed_annotations
                     else self.expression(annotation, set()))
            code.append(f"    annotations.set_item({rust_string(key)}, {value})?;")
        code.append("    let mut installed = function_factory.call1((defaults, keyword_defaults, annotations))?;")
        code.extend(f"    installed = decorator_{i}.call1((installed,))?;"
                    for i in reversed(range(len(declaration.decorator_list))))
        code.append(f"    namespace.set_item({self.name(declaration.name)}, installed)?;")
        return code

    def block(self, statements, bound, level=1, inside_loop=False, flow=False, owns_loop=True, loop_else=False):
        pad = "    " * level
        code = []
        for node in statements:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                code.extend(self.import_statement(node, pad))
            elif isinstance(node, ast.AnnAssign):
                code.extend(self.annotation_statement(node, bound, pad))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = f"{self.class_name}.{node.name}" if self.class_name else node.name
                compiled = self.generated_callable(node, bound, name)
                code.extend(self.bind(ast.Name(id=node.name), compiled, bound, pad))
            else:
                chunk, terminates = super().block((node,), bound, level, inside_loop, flow, owns_loop, loop_else)
                code.extend(chunk)
                if terminates:
                    return code, True
        return code, False

    def try_handlers(self, handlers, bound, level, inside_loop):
        if any(handler.name for handler in handlers):
            raise Unsupported("module exception alias")
        return super().try_handlers(handlers, bound, level, inside_loop)

    def delete_target(self, target, bound, pad):
        if self.class_name and isinstance(target, ast.Attribute):
            receiver = self.expression(target.value, bound)
            return [f"{pad}({receiver}).delattr({self.name(target.attr)})?;"]
        if isinstance(target, ast.Name):
            key = self.name(target.id)
            return [f"{pad}if let Err(error) = namespace.del_item({key}) {{",
                    f"{pad}    if error.is_instance_of::<pyo3::exceptions::PyKeyError>(py) {{",
                    f"{pad}        return Err(PyNameError::new_err(format!(\"name '{{}}' is not defined\", {key})));",
                    f"{pad}    }}",
                    f"{pad}    return Err(error);",
                    f"{pad}}}"]
        return super().delete_target(target, bound, pad)


def module_function(symbol, body, terminal, class_name, class_assembly, function_assembly):
    end = [] if terminal else ["    Ok(py.None().into_bound(py))"]
    parameters = ", namespace: &Bound<'py, PyAny>" if class_name else ""
    if class_assembly:
        parameters += ", class_body: &Bound<'py, PyAny>"
    if function_assembly:
        parameters += ", function_factory: &Bound<'py, PyAny>"
    namespace = [] if class_name else ["    let namespace = globals.as_any();"]
    return "\n".join((
        "#[pyfunction]",
        f"fn {symbol}<'py>(globals: &Bound<'py, PyDict>, builtins: &Bound<'py, PyDict>{parameters}) -> PyResult<Bound<'py, PyAny>> {{",
        "    let py = globals.py();",
        *namespace,
        *body,
        *end,
        "}",
    ))


def modules(repo, head):
    with subprocess.Popen(("git", "-C", str(repo), "cat-file", "--batch"), stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as blobs:
        for entry in filter(None, git(repo, "ls-tree", "-r", "-z", head, "quorune", "server", "simctl.py").split(b"\0")):
            metadata, raw_path = entry.split(b"\t", 1)
            mode, kind, oid = metadata.split()
            path = raw_path.decode()
            if kind == b"blob" and mode != b"120000" and group(path) and path.endswith(".py"):
                yield path, oid.decode(), read_blob(blobs, oid).decode()
        blobs.stdin.close()
        if blobs.wait():
            raise RuntimeError("Git could not read module-initializer sources")


def statement_groups(statements):
    """Keep all statements sharing a line in the same generated region."""
    pending = []
    for node in statements:
        if pending and node.lineno > pending[-1].end_lineno:
            yield pending
            pending = []
        pending.append(node)
    if pending:
        yield pending


def backend_alias(node):
    if isinstance(node, ast.Name):
        builtin = {"int": "Py<PyInt>", "str": "Py<PyString>", "float": "Py<PyFloat>", "bool": "Py<PyBool>"}
        if node.id in builtin:
            return builtin[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        for other, empty in ((node.left, node.right), (node.right, node.left)):
            if isinstance(empty, ast.Constant) and empty.value is None:
                return f"Option<{backend_alias(other)}>"
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
            and node.value.id == "tuple" and isinstance(node.slice, ast.Tuple)):
        return "(" + "".join(f"{backend_alias(entry)}, " for entry in node.slice.elts) + ")"
    raise Unsupported("backend type alias shape")


def generate(repo, revision, output, shard_lines):
    head = git(repo, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    rows, bodies, rejected, setups, retained, aliases = [], [], [], [], [], []

    def register(row, body, terminal):
        key = f"{row['path']}:{row.get('begin', 0)}:{row.get('scope_line', 0)}"
        row["symbol"] = "module_" + sha256(key.encode()).hexdigest()[:20]
        rows.append(row)
        bodies.append(module_function(row["symbol"], body, terminal, row.get("class_name"),
                                      row.get("requires_class_body", False), row.get("requires_function_factory", False)))

    def generate_scope(path, blob, lines, scope, postponed, scopes):
        owner = {"path": path, "blob": blob}
        if isinstance(scope, ast.ClassDef):
            owner.update(class_name=scope.name, scope_line=scope.lineno)
        class_name = owner.get("class_name")
        if any(isinstance(node, ast.AnnAssign) for node in own_scope(scope)):
            setup = {**owner, "kind": "annotation setup", "baseline_lines": 0}
            register(setup, ["    mark_namespace_annotations(namespace)?;"], False)
            setups.append(setup)
        for index, statements in enumerate(statement_groups(scope.body)):
            if len(statements) == 1 and isinstance(statements[0], ast.TypeAlias):
                declaration = statements[0]
                begin, end = declaration.lineno, declaration.end_lineno
                selected = lines[begin - 1:end]
                alias = {**owner, "begin": begin, "end": end, "kind": "Rust type alias",
                         "declared_type": declaration.name.id,
                         "source_sha256": sha256("\n".join(selected).encode()).hexdigest(),
                         "baseline_lines": sum(bool(line.strip()) for line in selected)}
                try:
                    if declaration.type_params:
                        raise Unsupported("generic backend type alias")
                    target = backend_alias(declaration.value)
                except Unsupported as error:
                    rejected.append({**alias, "reason": str(error)})
                else:
                    id_hash = sha256(f"{path}:{begin}".encode()).hexdigest()[:16]
                    alias["symbol"] = f"Alias_{id_hash}"
                    aliases.append((alias, target))
                continue
            if len(statements) == 1 and isinstance(statements[0], ast.ClassDef):
                declaration = statements[0]
                begin = min((item.lineno for item in declaration.decorator_list), default=declaration.lineno)
                end = declaration.body[0].lineno - 1
                if begin <= end:
                    selected = lines[begin - 1:end]
                    header = {**owner, "begin": begin, "end": end, "kind": "class assembly",
                              "declared_class": declaration.name, "requires_class_body": True,
                              "source_sha256": sha256("\n".join(selected).encode()).hexdigest(),
                              "baseline_lines": sum(bool(line.strip()) for line in selected)}
                    try:
                        body = ModuleLower(postponed, class_name, scopes).class_assembly(declaration)
                    except (Unsupported, UnicodeError) as error:
                        rejected.append({**header, "reason": str(error)})
                    else:
                        register(header, body, False)
                generate_scope(path, blob, lines, declaration, postponed, scopes)
                continue
            if len(statements) == 1 and isinstance(statements[0], (ast.FunctionDef, ast.AsyncFunctionDef)):
                declaration = statements[0]
                begin = min((item.lineno for item in declaration.decorator_list), default=declaration.lineno)
                end = declaration.body[0].lineno - 1
                if begin <= end:
                    selected = lines[begin - 1:end]
                    header = {**owner, "begin": begin, "end": end, "kind": "function assembly",
                              "declared_function": declaration.name, "requires_function_factory": True,
                              "source_sha256": sha256("\n".join(selected).encode()).hexdigest(),
                              "baseline_lines": sum(bool(line.strip()) for line in selected)}
                    try:
                        body = ModuleLower(postponed, class_name, scopes).function_assembly(declaration)
                    except (Unsupported, UnicodeError) as error:
                        rejected.append({**header, "reason": str(error)})
                    else:
                        register(header, body, False)
                continue
            if any(isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) for node in statements):
                continue
            begin, end = statements[0].lineno, statements[-1].end_lineno
            selected = lines[begin - 1:end]
            row = {**owner, "begin": begin, "end": end,
                   "kind": ", ".join(type(node).__name__ for node in statements),
                   "source_sha256": sha256("\n".join(selected).encode()).hexdigest(),
                   "baseline_lines": sum(bool(line.strip()) for line in selected)}
            lower = ModuleLower(postponed, class_name, scopes)
            try:
                prelude = []
                if index == 0 and ast.get_docstring(scope, clean=False) is not None:
                    doc = lower.expression(statements[0].value, set())
                    prelude = ['    if module_docstrings_enabled() {',
                               f'        namespace.set_item("__doc__", {doc})?;', "    }"]
                    statements = statements[1:]
                body, terminal = lower.block(statements, set())
            except (Unsupported, UnicodeError) as error:
                rejected.append({**row, "reason": str(error)})
                continue
            register(row, [*prelude, *body], terminal)

    for path, blob, source in modules(repo, head):
        tree = ast.parse(source, filename=path)
        postponed = any(isinstance(node, ast.ImportFrom) and node.module == "__future__"
                        and any(alias.name == "annotations" for alias in node.names) for node in tree.body)
        generate_scope(path, blob, source.splitlines(), tree, postponed, function_scopes(source, path, tree))
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.COMMENT and not token.line[:token.start[1]].strip():
                line = token.start[0]
                text = token.line.rstrip("\r\n")
                retained.append({"path": path, "line": line, "text": text})
    _, checksums = write_sharded_crate(
        output, rows, bodies, shard_lines, "module_init_shard", support=SUPPORT + MODULE_SUPPORT,
        library_name="_quorune_module_initializers", package_name="quorune-module-initializers",
    )
    comment_source = "\n".join((
        "// Standalone comments retained from the pinned Python sources.",
        "pub const RETAINED_SOURCE_COMMENTS: &[(&str, usize, &str)] = &[",
        *(f'    ({rust_string(row["path"])}, {row["line"]}, {rust_string(row["text"])}),' for row in retained),
        "];", "",
    ))
    comment_path = "src/source_comments.rs"
    (output / comment_path).write_text(comment_source, encoding="utf-8", newline="\n")
    checksums[comment_path] = sha256(comment_source.encode()).hexdigest()
    entry_path = output / "src" / "lib.rs"
    alias_source = "\n".join((
        "use pyo3::{Py, types::{PyBool, PyFloat, PyInt, PyString}};",
        *(f'pub type {row["symbol"]} = {target};' for row, target in aliases),
        "",
    ))
    alias_path = "src/source_aliases.rs"
    (output / alias_path).write_text(alias_source, encoding="utf-8", newline="\n")
    checksums[alias_path] = sha256(alias_source.encode()).hexdigest()
    entry = (entry_path.read_text(encoding="utf-8") + "\n#[allow(dead_code)]\nmod source_comments;\n"
             "\n#[allow(dead_code, unused_imports, non_camel_case_types)]\nmod source_aliases;\n")
    entry_path.write_text(entry, encoding="utf-8", newline="\n")
    checksums["src/lib.rs"] = sha256(entry.encode()).hexdigest()
    digest = sha256(json.dumps(checksums, sort_keys=True).encode()).hexdigest()
    report = {
        "source_commit": head, "generated_sha256": digest, "generated_file_sha256": checksums,
        "emitted": [row for row in rows if row.get("begin")] + [row for row, _ in aliases],
        "unrepresented": rejected, "namespace_setups": setups,
        "preserved_comments": [{"path": row["path"], "line": row["line"]} for row in retained],
    }
    (output / "module-initializer-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(rows) - len(setups)} module statements; {len(rejected)} need more lowering.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--shard-lines", type=int, default=3500)
    options = parser.parse_args()
    if options.shard_lines < 1:
        parser.error("--shard-lines must be positive")
    generate(options.repo.resolve(), options.revision, options.output.resolve(), options.shard_lines)
