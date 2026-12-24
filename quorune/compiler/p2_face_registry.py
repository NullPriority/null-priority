"""Modular auto-discovery registry for ``quorune/compiler/p2_wire_*.py`` face handlers.

Downstream card-wiring modules can drop a new file named ``quorune/compiler/p2_wire_<slug>.py``
without touching ``quorune/oracle_ir.py``. Each module declares handlers in one of two ways:

1. Define a module-level ``P2_FACE_HANDLERS`` sequence (or mapping) whose entries are:
   - ``P2FaceHandler(face_names, compile_fn, source=..., required_capabilities=...)``
   - ``(face_names, compile_fn)``
   - ``(face_names, compile_fn, required_capabilities)``
   - ``{face_name_or_frozenset: compile_fn}`` (when ``P2_FACE_HANDLERS`` is a ``Mapping``)

2. Or call ``register_p2_face_handler(face_names, compile_fn, *, source=..., required_capabilities=...)``
   at import time (also usable as a decorator).

Every ``compile_fn`` receives::

    compile_fn(
        faces,
        *,
        material_line_for=...,
        capability_registry=...,
        capability_profile=...,
    ) -> tuple[OracleFaceIR, ...]

Invariants:
- Modules are discovered in deterministic sorted stem order (``p2_wire_*.py``).
- Handlers within each module preserve declaration order.
- Conflicting registrations claiming the same face name from different sources raise ``ValueError``.
- Cards whose face names do not match any registered handler return ``faces`` immediately untouched.
- If a handler declares ``required_capabilities`` and any required capability is missing or untrusted
  for the active registry/profile, dispatch fails closed even if ``compile_fn`` erroneously leaves
  the affected face marked ``exact=True``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import importlib
import importlib.util
import os
from pathlib import Path
import sys
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, SourceSpan, append_residual

_COMPILER_DIR = Path(__file__).resolve().parent
_MODULE_GLOB = "p2_wire_*.py"
_SPECS_SUBDIR = "p2_wire_specs"
_SPEC_GLOB = "*.json"
_ATTR_NAME = "P2_FACE_HANDLERS"

CompileFacesFn = Callable[..., tuple[OracleFaceIR, ...]]


def _normalize_face_names(face_names: str | Iterable[str]) -> frozenset[str]:
    if isinstance(face_names, str):
        cleaned = face_names.strip()
        if not cleaned:
            raise ValueError("P2 face handler requires a non-empty face name")
        return frozenset({cleaned})
    if not isinstance(face_names, Iterable):
        raise TypeError(f"Expected face name or iterable of face names, got {type(face_names).__name__}")
    items: list[str] = []
    for raw in face_names:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"P2 face handler face name must be a non-empty string, got {raw!r}")
        items.append(raw.strip())
    if not items:
        raise ValueError("P2 face handler requires at least one face name")
    return frozenset(items)


def _normalize_capabilities(capabilities: str | Iterable[str] | None) -> tuple[str, ...]:
    if capabilities is None:
        return ()
    if isinstance(capabilities, str):
        cleaned = capabilities.strip()
        if not cleaned:
            raise ValueError("required_capabilities entries must be non-empty strings")
        return (cleaned,)
    if not isinstance(capabilities, Iterable):
        raise TypeError(f"required_capabilities must be an iterable of strings, got {type(capabilities).__name__}")
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in capabilities:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"required_capabilities entry must be a non-empty string, got {raw!r}")
        cap = raw.strip()
        if cap not in seen:
            seen.add(cap)
            normalized.append(cap)
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class P2FaceHandler:
    """One registered ``(face_names -> compile_fn)`` card-face lowering hook."""

    face_names: frozenset[str]
    compile_fn: CompileFacesFn
    source: str = "manual"
    required_capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        norm_faces = _normalize_face_names(self.face_names)
        if not callable(self.compile_fn):
            raise TypeError(f"P2 face handler compile_fn must be callable (source={self.source!r})")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("P2 face handler source must be a non-empty string")
        norm_caps = _normalize_capabilities(self.required_capabilities)
        object.__setattr__(self, "face_names", norm_faces)
        object.__setattr__(self, "required_capabilities", norm_caps)


def _coerce_handler_entry(entry: Any, *, source: str) -> P2FaceHandler:
    if isinstance(entry, P2FaceHandler):
        return (
            entry
            if entry.source != "manual"
            else P2FaceHandler(
                face_names=entry.face_names,
                compile_fn=entry.compile_fn,
                source=source,
                required_capabilities=entry.required_capabilities,
            )
        )
    if isinstance(entry, tuple):
        if len(entry) == 2:
            face_names, compile_fn = entry
            return P2FaceHandler(
                face_names=_normalize_face_names(face_names),
                compile_fn=compile_fn,
                source=source,
            )
        if len(entry) == 3:
            face_names, compile_fn, required_caps = entry
            return P2FaceHandler(
                face_names=_normalize_face_names(face_names),
                compile_fn=compile_fn,
                source=source,
                required_capabilities=_normalize_capabilities(required_caps),
            )
    raise ValueError(
        f"Invalid {_ATTR_NAME} entry in {source!r}: expected P2FaceHandler, "
        "(face_names, compile_fn), or (face_names, compile_fn, required_capabilities)"
    )


def _extract_module_handlers(module: Any, *, source: str) -> tuple[P2FaceHandler, ...]:
    raw = getattr(module, _ATTR_NAME, None)
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        handlers = [
            P2FaceHandler(
                face_names=_normalize_face_names(face_key),
                compile_fn=compile_fn,
                source=source,
            )
            for face_key, compile_fn in raw.items()
        ]
        return tuple(handlers)
    if isinstance(raw, (list, tuple)):
        return tuple(_coerce_handler_entry(entry, source=source) for entry in raw)
    raise TypeError(f"{source}.{_ATTR_NAME} must be a sequence or mapping, got {type(raw).__name__}")


def _validate_no_collisions(handlers: Sequence[P2FaceHandler]) -> tuple[P2FaceHandler, ...]:
    owners: dict[str, str] = {}
    for handler in handlers:
        for face_name in sorted(handler.face_names):
            previous = owners.get(face_name)
            if previous is not None and previous != handler.source:
                raise ValueError(
                    f"Duplicate P2 face handler registration for {face_name!r}: "
                    f"{previous!r} vs {handler.source!r}"
                )
            owners[face_name] = handler.source
    return tuple(handlers)


_DirStamp = tuple[int, int] | None
_FileStamp = tuple[str, int, int]
_CacheFingerprint = tuple[_DirStamp, _DirStamp, tuple[_FileStamp, ...]]
_FaceIndex = dict[str, tuple[P2FaceHandler, ...]]
_CacheEntry = tuple[_CacheFingerprint, tuple[P2FaceHandler, ...], _FaceIndex]

_MANUAL_HANDLERS: list[P2FaceHandler] = []
_DISCOVERED_CACHE: dict[Path, _CacheEntry] = {}


def _stat_stamp(path: str | Path) -> _DirStamp:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _file_stamps(paths: Sequence[Path]) -> tuple[_FileStamp, ...] | None:
    stamps: list[_FileStamp] = []
    for path in paths:
        raw_path = str(path)
        try:
            st = os.stat(raw_path)
        except OSError:
            return None
        stamps.append((raw_path, st.st_mtime_ns, st.st_size))
    return tuple(stamps)


def _stamps_match(file_fp: tuple[_FileStamp, ...]) -> bool:
    for raw_path, mtime_ns, size in file_fp:
        try:
            st = os.stat(raw_path)
        except OSError:
            return False
        if st.st_mtime_ns != mtime_ns or st.st_size != size:
            return False
    return True


def _build_face_index(handlers: Sequence[P2FaceHandler]) -> _FaceIndex:
    buckets: dict[str, list[P2FaceHandler]] = {}
    for handler in handlers:
        for face_name in handler.face_names:
            buckets.setdefault(face_name, []).append(handler)
    return {face_name: tuple(items) for face_name, items in buckets.items()}


def register_p2_face_handler(
    face_names: str | Iterable[str],
    compile_fn: CompileFacesFn | None = None,
    *,
    source: str | None = None,
    required_capabilities: str | Iterable[str] | None = None,
) -> Any:
    """Register a P2 face handler directly or as a decorator."""
    norm_faces = _normalize_face_names(face_names)
    norm_caps = _normalize_capabilities(required_capabilities)

    def _register(fn: CompileFacesFn) -> CompileFacesFn:
        resolved_source = source or getattr(fn, "__module__", None) or "manual"
        handler = P2FaceHandler(
            face_names=norm_faces,
            compile_fn=fn,
            source=resolved_source,
            required_capabilities=norm_caps,
        )
        _validate_no_collisions((*_MANUAL_HANDLERS, handler))
        _MANUAL_HANDLERS.append(handler)
        return fn

    if compile_fn is not None:
        return _register(compile_fn)
    return _register


def clear_manual_p2_face_handlers() -> None:
    """Clear manually registered handlers (for isolated unit tests)."""
    _MANUAL_HANDLERS.clear()


def reset_p2_face_registry_cache() -> None:
    """Clear cached auto-discovery results (for isolated unit tests)."""
    _DISCOVERED_CACHE.clear()


def _load_module_from_path(path: Path, *, is_default_dir: bool) -> Any:
    stem = path.stem
    if is_default_dir:
        return importlib.import_module(f"quorune.compiler.{stem}")
    module_name = f"_quorune_p2_wire_ext_{hash(path.resolve()) & 0xFFFFFFFF:08x}_{stem}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load P2 wire module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def _discover_with_index(
    search_dir: Path | None = None,
    *,
    refresh: bool = False,
) -> tuple[tuple[P2FaceHandler, ...], _FaceIndex]:
    target_dir = _COMPILER_DIR if search_dir is None else Path(search_dir).resolve()
    specs_dir = target_dir / _SPECS_SUBDIR
    dir_stamps = (_stat_stamp(target_dir), _stat_stamp(specs_dir))

    cached = None if refresh else _DISCOVERED_CACHE.get(target_dir)
    if cached is not None:
        cached_fp, discovered, face_index = cached
        if (
            cached_fp[0] == dir_stamps[0]
            and cached_fp[1] == dir_stamps[1]
            and _stamps_match(cached_fp[2])
        ):
            return discovered, face_index

    is_default_dir = target_dir == _COMPILER_DIR
    module_paths = (
        tuple(sorted(target_dir.glob(_MODULE_GLOB), key=lambda p: p.stem))
        if dir_stamps[0] is not None
        else ()
    )
    spec_paths = (
        tuple(sorted(specs_dir.glob(_SPEC_GLOB), key=lambda p: p.stem))
        if dir_stamps[1] is not None and specs_dir.is_dir()
        else ()
    )

    collected: list[P2FaceHandler] = []
    prior_manual = len(_MANUAL_HANDLERS)
    for path in module_paths:
        module_start = len(_MANUAL_HANDLERS)
        module = _load_module_from_path(path, is_default_dir=is_default_dir)
        explicit = _extract_module_handlers(module, source=path.stem)
        collected.extend(explicit)
        if not explicit and len(_MANUAL_HANDLERS) > module_start:
            # Preserve import-time decorator registrations in deterministic module order,
            # normalizing synthetic loader module names to the canonical file stem.
            for handler in _MANUAL_HANDLERS[module_start:]:
                collected.append(
                    handler
                    if is_default_dir
                    else P2FaceHandler(
                        face_names=handler.face_names,
                        compile_fn=handler.compile_fn,
                        source=path.stem,
                        required_capabilities=handler.required_capabilities,
                    )
                )
    if not is_default_dir and len(_MANUAL_HANDLERS) > prior_manual:
        del _MANUAL_HANDLERS[prior_manual:]
    if spec_paths:
        from .p2_wire_specs import load_p2_wire_spec_handlers

        collected.extend(
            load_p2_wire_spec_handlers(specs_dir, existing_handlers=collected)
        )
    discovered = _validate_no_collisions(collected)
    face_index = _build_face_index(discovered)
    file_stamps = _file_stamps((*module_paths, *spec_paths))
    if file_stamps is not None:
        _DISCOVERED_CACHE[target_dir] = (
            (dir_stamps[0], dir_stamps[1], file_stamps),
            discovered,
            face_index,
        )
    else:
        _DISCOVERED_CACHE.pop(target_dir, None)
    return discovered, face_index


def discover_p2_face_handlers(
    search_dir: Path | None = None,
    *,
    refresh: bool = False,
    include_manual: bool = True,
) -> tuple[P2FaceHandler, ...]:
    """Discover and return registered P2 face handlers in deterministic sorted-module order."""
    discovered, _ = _discover_with_index(search_dir=search_dir, refresh=refresh)

    if not include_manual or not _MANUAL_HANDLERS:
        return discovered
    seen_keys = {(h.source, h.face_names, h.compile_fn) for h in discovered}
    merged = list(discovered)
    for handler in _MANUAL_HANDLERS:
        key = (handler.source, handler.face_names, handler.compile_fn)
        if key not in seen_keys:
            seen_keys.add(key)
            merged.append(handler)
    return _validate_no_collisions(merged)


def _enforce_required_capabilities_fail_closed(
    faces: tuple[OracleFaceIR, ...],
    *,
    handler: P2FaceHandler,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[OracleFaceIR, ...]:
    if not handler.required_capabilities:
        return faces
    gate = explicit_capabilities_gate(
        handler.required_capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if not gate.blockers:
        return faces

    missing_set = set(gate.blockers)
    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name not in handler.face_names:
            updated.append(face)
            continue
        existing_blockers = {
            blocker
            for residual in face.residuals
            for blocker in residual.blockers
        }
        if missing_set.issubset(existing_blockers) and not face.exact:
            updated.append(face)
            continue
        residuals = list(face.residuals)
        end = len(face.oracle_text)
        append_residual(
            residuals,
            kind="dependency_contract",
            text=face.oracle_text,
            span=SourceSpan(0, end, 1),
            reason=(
                f"P2 wire handler {handler.source!r} requires trusted capabilities "
                f"that are missing or untrusted for profile {capability_profile!r}."
            ),
            blockers=gate.blockers,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=face.nodes,
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def dispatch_p2_face_handlers(
    faces: tuple[OracleFaceIR, ...],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    handlers: Sequence[P2FaceHandler] | None = None,
) -> tuple[OracleFaceIR, ...]:
    """Invoke every matching registered P2 face handler in deterministic order.

    Returns ``faces`` unchanged immediately when no registered handler matches any face name.
    """
    if handlers is None and not _MANUAL_HANDLERS:
        active_handlers, face_index = _discover_with_index()
        if not active_handlers:
            return faces
        if len(faces) == 1:
            matching = list(face_index.get(faces[0].face_name, ()))
        else:
            matched_ids: set[int] = set()
            for face in faces:
                for handler in face_index.get(face.face_name, ()):
                    matched_ids.add(id(handler))
            if not matched_ids:
                return faces
            matching = [h for h in active_handlers if id(h) in matched_ids]
        if not matching:
            return faces
    else:
        active_handlers = discover_p2_face_handlers() if handlers is None else tuple(handlers)
        if not active_handlers:
            return faces
        face_names = {face.face_name for face in faces}
        matching = [h for h in active_handlers if face_names & h.face_names]
        if not matching:
            return faces

    expected_names = tuple(face.face_name for face in faces)
    current = faces
    for handler in matching:
        result = handler.compile_fn(
            current,
            material_line_for=material_line_for,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        result_tuple = tuple(result)
        if tuple(face.face_name for face in result_tuple) != expected_names:
            raise ValueError(
                f"P2 face handler {handler.source!r} changed face structure: "
                f"expected {expected_names!r}, got {tuple(f.face_name for f in result_tuple)!r}"
            )
        current = _enforce_required_capabilities_fail_closed(
            result_tuple,
            handler=handler,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    return current


__all__ = [
    "P2FaceHandler",
    "clear_manual_p2_face_handlers",
    "discover_p2_face_handlers",
    "dispatch_p2_face_handlers",
    "register_p2_face_handler",
    "reset_p2_face_registry_cache",
]
