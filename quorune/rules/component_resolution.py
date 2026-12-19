from __future__ import annotations

import ast
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path


def component_source_root() -> Path:
    return Path(__file__).resolve().parents[1]


def decode_utf8_source(source: bytes) -> str:
    return source.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


# Keep a full registry validation's source exports resident for the next pass.
def _module_exports(source: str) -> frozenset[str] | None:
    """Cache immutable exports by exact decoded source, never file metadata."""
    parser = ast.parse
    return _cached_module_exports(source, parser, getattr(parser, "__code__", None))


@lru_cache(maxsize=16384)
def _cached_module_exports(source, parser, _parser_code):
    try:
        tree = parser(source)
    except SyntaxError:
        return None
    exported = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }
    exported.update(
        target.id
        for node in tree.body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (
            node.targets if isinstance(node, ast.Assign) else (node.target,)
        )
        if isinstance(target, ast.Name)
    )
    return frozenset(exported)


class _ComponentSources:
    def __init__(self, *, capture_bytes: bool = False) -> None:
        self.root = component_source_root()
        self.modules: dict[tuple[str, ...], Path | None] = {}
        self.containing_directories: dict[Path, bool] = {}
        self.exports: dict[Path, frozenset[str] | None] = {}
        self.files: dict[Path, bool] = {}
        self.source_bytes: dict[Path, bytes] | None = {} if capture_bytes else None

    def _is_file(self, path: Path) -> bool:
        exists = path.is_file()
        if self.source_bytes is not None and self.files.setdefault(path, exists) != exists:
            self.source_bytes = None
        return exists

    def module(self, parts: tuple[str, ...]) -> Path | None:
        if parts not in self.modules:
            relative = self.root.joinpath(*parts)
            module = relative.with_suffix(".py")
            parent = module.parent
            if parent not in self.containing_directories:
                self.containing_directories[parent] = parent.is_dir()
            if not self.containing_directories[parent]:
                self.modules[parts] = None
            elif self._is_file(module):
                self.modules[parts] = module
            else:
                package = relative / "__init__.py"
                self.modules[parts] = package if self._is_file(package) else None
        return self.modules[parts]

    def symbols(self, module: Path) -> frozenset[str] | None:
        if module not in self.exports:
            try:
                if self.source_bytes is None:
                    source = module.read_text(encoding="utf-8")
                else:
                    source = decode_utf8_source(self._capture_bytes(module))
                self.exports[module] = _module_exports(source)
            except (OSError, UnicodeError):
                self.source_bytes = None
                self.exports[module] = None
        return self.exports[module]

    def _capture_bytes(self, module: Path) -> bytes:
        sources = self.source_bytes
        assert sources is not None
        if module not in sources:
            sources[module] = module.read_bytes()
        return sources[module]

    def observe_module(self, module: Path) -> None:
        if self.source_bytes is not None:
            try:
                self._capture_bytes(module)
            except OSError:
                # Module-only declarations require existence. An unreadable
                # module can satisfy that check but cannot earn reuse.
                self.source_bytes = None


_COMPONENT_SOURCES: ContextVar[_ComponentSources | None] = ContextVar(
    "component_sources", default=None
)


@contextmanager
def _component_source_snapshot(*, capture_bytes: bool = False):
    """Read each implementation module at most once in a registry validation."""
    existing = _COMPONENT_SOURCES.get()
    if existing is not None:
        yield existing
        return
    sources = _ComponentSources(capture_bytes=capture_bytes)
    token = _COMPONENT_SOURCES.set(sources)
    try:
        yield sources
    finally:
        _COMPONENT_SOURCES.reset(token)


component_resolution_snapshot = _component_source_snapshot


def implementation_component_resolves(component: str) -> bool:
    """Resolve a package component without importing runtime game modules."""
    prefix = "quorune."
    if not component.startswith(prefix):
        return False
    parts = tuple(component.removeprefix(prefix).split("."))
    sources = _COMPONENT_SOURCES.get() or _ComponentSources()
    for length in range(len(parts), 0, -1):
        module = sources.module(parts[:length])
        if module is None:
            continue
        if length == len(parts):
            sources.observe_module(module)
            return True
        exported = sources.symbols(module)
        return exported is not None and parts[length] in exported
    return False


def component_resolution_policy():
    """Live decoder and path policies used by component-source observations."""
    functions = (
        _component_source_snapshot, getattr(_component_source_snapshot, "__wrapped__", None),
        component_source_root, decode_utf8_source, implementation_component_resolves,
        _ComponentSources.__init__, _ComponentSources.module, _ComponentSources.symbols,
        _ComponentSources._is_file, _ComponentSources._capture_bytes, _ComponentSources.observe_module,
        _module_exports, _cached_module_exports, getattr(_cached_module_exports, "__wrapped__", None), ast.parse,
        Path.resolve, Path.stat, Path.is_dir, Path.is_file, Path.open, Path.read_text, Path.read_bytes,
    )
    return (
        tuple((function, getattr(function, "__code__", None)) for function in functions),
        ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Assign, ast.AnnAssign, ast.Name,
    )
