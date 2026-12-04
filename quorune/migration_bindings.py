"""Activate a verified Rust migration pack before the rules modules load."""
from __future__ import annotations

import ast
import atexit
from collections import Counter, defaultdict
from functools import wraps
from hashlib import file_digest, sha256
from importlib.machinery import PathFinder, SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
import inspect
import json
from pathlib import Path
import sys


_BINDING_NAME = "__quorune_bind_rust_owner__"
_PACK_FORMATS = {1, 2}


def bind_generated_owner(original, native, arguments, *, first_call=None, links=None):
    """Give a Rust route the original CPython argument binding and defaults."""
    parameters = inspect.signature(original, follow_wrapped=False).parameters
    if set(arguments) != parameters.keys():
        raise ValueError(f"Rust arguments differ from {original.__qualname__}")
    groups = defaultdict(list)
    for parameter in parameters.values():
        groups[parameter.kind].append(ast.arg(arg=parameter.name))
    namespace = {}

    def capture(name, value):
        while name in parameters:
            name = "_" + name
        namespace[name] = value
        return ast.Name(id=name, ctx=ast.Load())

    invoke = capture("_native_owner", native)
    if first_call is not None:
        def execute_once(values, source_globals, source_builtins, *extra):
            namespace[invoke.id] = native
            first_call()
            return native(values, source_globals, source_builtins, *extra)

        namespace[invoke.id] = execute_once
    source_globals = capture("_native_globals", original.__globals__)
    source_builtins = capture("_native_builtins", original.__builtins__)
    invoke_arguments = [
        ast.Tuple(elts=[ast.Name(id=name, ctx=ast.Load()) for name in arguments], ctx=ast.Load()),
        source_globals,
        source_builtins,
    ]
    if links is not None:
        invoke_arguments.append(capture("_native_links", links))
    definition = ast.FunctionDef(
        name="invoke",
        args=ast.arguments(
            posonlyargs=groups[inspect.Parameter.POSITIONAL_ONLY],
            args=groups[inspect.Parameter.POSITIONAL_OR_KEYWORD],
            vararg=next(iter(groups[inspect.Parameter.VAR_POSITIONAL]), None),
            kwonlyargs=groups[inspect.Parameter.KEYWORD_ONLY],
            kw_defaults=[None] * len(groups[inspect.Parameter.KEYWORD_ONLY]),
            kwarg=next(iter(groups[inspect.Parameter.VAR_KEYWORD]), None),
            defaults=[],
        ),
        body=[ast.Return(value=ast.Call(
            func=invoke,
            args=invoke_arguments,
            keywords=[],
        ))],
        decorator_list=[],
        type_params=[],
    )
    module = ast.fix_missing_locations(ast.Module(body=[definition], type_ignores=[]))
    exec(compile(module, "<Rust migration binding>", "exec"), namespace)
    bound = namespace["invoke"]
    bound.__code__ = bound.__code__.replace(co_name=original.__name__, co_qualname=original.__qualname__)
    bound.__defaults__ = original.__defaults__
    bound.__kwdefaults__ = original.__kwdefaults__
    return wraps(original)(bound)


def source_checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def migration_definitions(tree):
    """Match the generator's module functions and direct class members."""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            yield node.name, node
        elif isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, ast.FunctionDef):
                    yield f"{node.name}.{member.name}", member


class _MigrationLoader(SourceFileLoader):
    def __init__(self, original, plan, pack):
        super().__init__(original.name, original.path)
        self.plan = plan
        self.pack = pack

    def exec_module(self, module):
        raw = self.get_data(self.path)
        if sha256(raw).hexdigest() != self.plan["source_sha256"]:
            raise ImportError(f"Rust migration source differs for {self.name}")
        tree = ast.parse(raw, filename=self.path)
        routes = self.plan["functions"]
        selected = {}
        for qualified, node in migration_definitions(tree):
            if qualified in routes and node.lineno == routes[qualified][0]:
                node.decorator_list.append(ast.copy_location(ast.Name(id=_BINDING_NAME, ctx=ast.Load()), node))
                selected[qualified] = routes[qualified]
        if selected.keys() != routes.keys():
            raise ImportError(f"Rust migration source no longer defines the expected routes in {self.name}")

        def bind(original):
            _, symbol, arguments, *library = selected[original.__qualname__]
            library_id = library[0] if library else None
            extension = self.pack.extensions[library_id]
            native = getattr(extension, symbol)
            if self.pack.trace is not None:
                identity = f"{self.plan['path']}:{original.__qualname__}"
                if self.pack.trace_mode == "hits":
                    self.pack.trace.setdefault(identity, 0)

                    def note_execution():
                        self.pack.trace[identity] = 1

                    return bind_generated_owner(original, native, arguments, first_call=note_execution)
                native = self.pack.measure(identity, native)
            elif ((registry := getattr(extension, "__quorune_native_symbols__", None)) is not None
                  or getattr(extension, "__quorune_linked_calls__", False)):
                table = self.pack.links_by_library.setdefault(library_id, {})
                links = (table, registry) if registry is not None else table
                bound = bind_generated_owner(original, native, arguments, links=links)
                if ("." not in original.__qualname__ and type(original.__globals__) is dict
                        and type(original.__builtins__) is dict):
                    table[symbol] = bound, bound.__code__, original.__globals__, original.__builtins__
                return bound
            return bind_generated_owner(original, native, arguments)

        namespace = vars(module)
        if _BINDING_NAME in namespace:
            raise ImportError(f"Rust migration binding name already exists in {self.name}")
        namespace[_BINDING_NAME] = bind
        try:
            code = compile(ast.fix_missing_locations(tree), self.path, "exec", dont_inherit=True)
            exec(code, namespace)
        finally:
            namespace.pop(_BINDING_NAME, None)


class MigrationPack:
    def __init__(self, manifest_path, trace_path=None, *, trace_mode="counts"):
        if trace_mode not in {"hits", "counts"}:
            raise ValueError("Unsupported Rust migration trace mode")
        self.manifest_path = Path(manifest_path).resolve()
        self.manifest = json.loads(self.manifest_path.read_bytes())
        self.links_by_library = {}
        if self.manifest["format"] not in _PACK_FORMATS:
            raise ValueError("Unsupported Rust migration pack format")
        if self.manifest["format"] == 1:
            self.extensions = {None: self.load_library(self.manifest["library"], self.manifest["library_sha256"])}
        else:
            self.extensions = {digest: self.load_library(filename, digest) for digest, filename
                               in self.manifest["libraries"].items()}
        self.trace = Counter() if trace_path is not None else None
        self.trace_mode = trace_mode
        if trace_path is not None:
            atexit.register(self.save_trace, Path(trace_path))

    def load_library(self, filename, digest):
        if Path(filename).name != filename:
            raise ValueError("A Rust migration library must be next to its manifest")
        library = self.manifest_path.with_name(filename)
        if source_checksum(library) != digest:
            raise ValueError("The Rust migration library does not match its manifest")
        spec = spec_from_file_location("_quorune_object_functions", library)
        if spec is None or spec.loader is None:
            raise ImportError("The Rust migration pack has no loadable extension")
        extension = module_from_spec(spec)
        spec.loader.exec_module(extension)
        return extension

    def measure(self, identity, native):
        self.trace.setdefault(identity, 0)

        def execute(arguments, source_globals, source_builtins):
            self.trace[identity] += 1
            return native(arguments, source_globals, source_builtins)

        return execute

    def save_trace(self, path):
        report = {"manifest_sha256": source_checksum(self.manifest_path),
                  "source_commit": self.manifest["source_commit"], "trace_mode": self.trace_mode,
                  "executed": dict(self.trace)}
        path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def wrap_spec(self, spec):
        plan = self.manifest["modules"].get(spec.name)
        if plan is not None and isinstance(spec.loader, SourceFileLoader):
            spec.loader = _MigrationLoader(spec.loader, plan, self)
        return spec

    def find_spec(self, fullname, path=None, target=None):
        if fullname not in self.manifest["modules"]:
            return None
        spec = PathFinder.find_spec(fullname, path, target)
        return self.wrap_spec(spec) if spec else None


def enable_migration_pack(manifest_path, trace_path=None, *, trace_mode="counts"):
    pack = MigrationPack(manifest_path, trace_path, trace_mode=trace_mode)
    sys.meta_path.insert(sys.meta_path.index(PathFinder), pack)
    return pack
