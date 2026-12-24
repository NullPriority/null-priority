from __future__ import annotations

import ast
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sys
import threading


_STOCK_AST_PARSE = ast.parse
_STOCK_AST_PARSE_CODE = getattr(_STOCK_AST_PARSE, "__code__", None)
_STOCK_AST_NODE_TYPES = (
    ast.ClassDef,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.Assign,
    ast.AnnAssign,
    ast.Name,
)
_EXPORT_CACHE_SCHEMA_VERSION = 1
_EXPORT_CACHE_DIR_NAME = Path("local") / "cache"
_EXPORT_CACHE_FILENAME = f"component_exports_v{_EXPORT_CACHE_SCHEMA_VERSION}.json"
_EXPORT_CACHE_MAX_ENTRIES = 16384
_PYTHON_VERSION = (sys.version_info.major, sys.version_info.minor)
_HEX_SHA256 = frozenset("0123456789abcdef")


def component_source_root() -> Path:
    return Path(__file__).resolve().parents[1]


def decode_utf8_source(source: bytes) -> str:
    return source.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _stock_export_policy_active() -> bool:
    return (
        ast.parse is _STOCK_AST_PARSE
        and getattr(ast.parse, "__code__", None) is _STOCK_AST_PARSE_CODE
        and (
            ast.ClassDef,
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.Assign,
            ast.AnnAssign,
            ast.Name,
        )
        == _STOCK_AST_NODE_TYPES
    )


def _export_cache_path(root: Path) -> Path:
    return root.parent / _EXPORT_CACHE_DIR_NAME / _EXPORT_CACHE_FILENAME


def _load_persisted_exports(
    root: Path,
) -> dict[str, tuple[int, str, frozenset[str]]]:
    path = _export_cache_path(root)
    try:
        resolved_root = str(root.resolve())
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeError, ValueError):
        return {}
    if not isinstance(data, dict) or set(data) != {
        "schema_version",
        "python_version",
        "root",
        "entries",
    }:
        return {}
    if (
        type(data["schema_version"]) is not int
        or data["schema_version"] != _EXPORT_CACHE_SCHEMA_VERSION
        or data["python_version"] != list(_PYTHON_VERSION)
        or data["root"] != resolved_root
        or not isinstance(data["entries"], dict)
        or len(data["entries"]) > _EXPORT_CACHE_MAX_ENTRIES
    ):
        return {}
    entries: dict[str, tuple[int, str, frozenset[str]]] = {}
    for rel_path, record in data["entries"].items():
        if type(rel_path) is not str or not isinstance(record, list) or len(record) != 3:
            return {}
        size, digest, names = record
        if (
            type(size) is not int
            or size < 0
            or type(digest) is not str
            or len(digest) != 64
            or not _HEX_SHA256.issuperset(digest)
            or not isinstance(names, list)
            or any(type(name) is not str for name in names)
        ):
            return {}
        entries[rel_path] = (size, digest, frozenset(names))
    return entries


def _save_persisted_exports(
    root: Path,
    entries: dict[str, tuple[int, str, frozenset[str]]],
) -> None:
    if len(entries) > _EXPORT_CACHE_MAX_ENTRIES:
        return
    path = _export_cache_path(root)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        payload = {
            "schema_version": _EXPORT_CACHE_SCHEMA_VERSION,
            "python_version": list(_PYTHON_VERSION),
            "root": str(root.resolve()),
            "entries": {
                rel_path: [size, digest, sorted(exports)]
                for rel_path, (size, digest, exports) in sorted(entries.items())
            },
        }
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_bytes(encoded)
        os.replace(tmp_path, path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


class _PersistedExportCache:
    """Content-verified disk cache of top-level module exports per source root."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()
        self.entries = _load_persisted_exports(root)
        self.dirty = False

    def lookup(self, rel_path: str, size: int, digest: str) -> frozenset[str] | None:
        with self.lock:
            record = self.entries.get(rel_path)
            if record is not None and record[0] == size and record[1] == digest:
                return record[2]
        return None

    def store(self, rel_path: str, size: int, digest: str, exports: frozenset[str]) -> None:
        with self.lock:
            current = self.entries.get(rel_path)
            if current is not None and current[0] == size and current[1] == digest and current[2] == exports:
                return
            if current is None and len(self.entries) >= _EXPORT_CACHE_MAX_ENTRIES:
                return
            self.entries[rel_path] = (size, digest, exports)
            self.dirty = True

    def flush(self) -> None:
        with self.lock:
            if not self.dirty:
                return
            snapshot = dict(self.entries)
            self.dirty = False
        _save_persisted_exports(self.root, snapshot)


_PERSISTED_CACHE_LOCK = threading.Lock()
_PERSISTED_CACHE_BY_ROOT: dict[Path, _PersistedExportCache] = {}


def _get_persisted_export_cache(root: Path) -> _PersistedExportCache:
    with _PERSISTED_CACHE_LOCK:
        cache = _PERSISTED_CACHE_BY_ROOT.get(root)
        if cache is None:
            cache = _PersistedExportCache(root)
            _PERSISTED_CACHE_BY_ROOT[root] = cache
        return cache


def _reset_persisted_export_cache(root: Path | None = None) -> None:
    with _PERSISTED_CACHE_LOCK:
        if root is None:
            _PERSISTED_CACHE_BY_ROOT.clear()
        else:
            _PERSISTED_CACHE_BY_ROOT.pop(root, None)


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


def _module_exports_for_path(
    root: Path,
    module: Path,
    source: str,
    cache: _PersistedExportCache | None = None,
) -> frozenset[str] | None:
    if not _stock_export_policy_active():
        return _module_exports(source)
    try:
        rel_path = module.relative_to(root).as_posix()
        encoded = source.encode("utf-8")
    except (ValueError, UnicodeEncodeError):
        return _module_exports(source)
    size = len(encoded)
    digest = hashlib.sha256(encoded).hexdigest()
    target = cache if cache is not None else _get_persisted_export_cache(root)
    cached = target.lookup(rel_path, size, digest)
    if cached is not None:
        return cached
    exports = _module_exports(source)
    if exports is not None:
        target.store(rel_path, size, digest, exports)
    return exports


class _ComponentSources:
    def __init__(self, *, capture_bytes: bool = False) -> None:
        self.root = component_source_root()
        self.modules: dict[tuple[str, ...], Path | None] = {}
        self.containing_directories: dict[Path, bool] = {}
        self.exports: dict[Path, frozenset[str] | None] = {}
        self.files: dict[Path, bool] = {}
        self.source_bytes: dict[Path, bytes] | None = {} if capture_bytes else None
        self._persisted_cache: _PersistedExportCache | None = (
            _get_persisted_export_cache(self.root) if _stock_export_policy_active() else None
        )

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
                self.exports[module] = _module_exports_for_path(
                    self.root, module, source, self._persisted_cache
                )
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
        if sources._persisted_cache is not None:
            sources._persisted_cache.flush()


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
        _module_exports, _cached_module_exports, getattr(_cached_module_exports, "__wrapped__", None),
        _module_exports_for_path, _stock_export_policy_active, _export_cache_path,
        _load_persisted_exports, _save_persisted_exports, _get_persisted_export_cache,
        _reset_persisted_export_cache, _PersistedExportCache.__init__, _PersistedExportCache.lookup,
        _PersistedExportCache.store, _PersistedExportCache.flush,
        ast.parse, hashlib.sha256, json.loads, json.dumps,
        Path.resolve, Path.stat, Path.is_dir, Path.is_file, Path.open, Path.read_text, Path.read_bytes,
    )
    return (
        tuple((function, getattr(function, "__code__", None)) for function in functions),
        ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Assign, ast.AnnAssign, ast.Name,
    )
