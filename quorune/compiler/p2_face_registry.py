"""Unified neutral auto-discovery registry for card-face lowering handlers.

Handles three ordered tiers in a single deterministic registry (preserving legacy
``P2*`` names as direct aliases):

1. Built-in static rule-module handlers (default compiler directory only).
2. Auto-discovered ``quorune/compiler/p2_wire_*.py`` modules (excluding helper modules
   listed in ``_EXCLUDED_MODULE_STEMS``), sorted by stem.
3. Declarative JSON specs in ``quorune/compiler/p2_wire_specs/*.json``, sorted by stem.
4. Manually registered handlers via ``register_face_handler`` / ``register_p2_face_handler``.

Each Python wiring module declares handlers in one of two ways:

1. Define a module-level ``P2_FACE_HANDLERS`` sequence (or mapping) whose entries are:
   - ``FaceHandler(face_names, compile_fn, source=..., required_capabilities=...)``
   - ``(face_names, compile_fn)``
   - ``(face_names, compile_fn, required_capabilities)``
   - ``{face_name_or_frozenset: compile_fn}`` (when ``P2_FACE_HANDLERS`` is a ``Mapping``)

2. Or call ``register_face_handler(face_names, compile_fn, *, source=..., required_capabilities=...)``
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
- Built-in handlers are prepended only for the default compiler directory, in explicit order.
- Modules and JSON specs are discovered in deterministic sorted stem order.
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

from ..native_rules import native as _native
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, SourceSpan, append_residual

_COMPILER_DIR = Path(__file__).resolve().parent
_MODULE_GLOB = "p2_wire_*.py"
_EXCLUDED_MODULE_STEMS = frozenset({"p2_wire_helpers"})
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
    recognition_profiles: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        norm_faces = _normalize_face_names(self.face_names)
        if not callable(self.compile_fn):
            raise TypeError(f"P2 face handler compile_fn must be callable (source={self.source!r})")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("P2 face handler source must be a non-empty string")
        if self.recognition_profiles not in ((), ("traditional", "commander_duel")):
            raise ValueError("Recognition-only profiles must be Traditional and Commander Duel")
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
                recognition_profiles=entry.recognition_profiles,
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
_SpecCapabilityIndex = dict[str, frozenset[str]]
_CacheEntry = tuple[_CacheFingerprint, tuple[P2FaceHandler, ...], _FaceIndex, _SpecCapabilityIndex]

_MANUAL_HANDLERS: list[P2FaceHandler] = []
_MODULE_DECORATOR_HANDLERS: dict[Path, list[P2FaceHandler]] = {}
_ACTIVE_DISCOVERY_MODULE: tuple[Path, str, bool, list[P2FaceHandler]] | None = None
_DISCOVERED_CACHE: dict[Path, _CacheEntry] = {}
_BUILTIN_FACE_HANDLERS_CACHE: tuple[P2FaceHandler, ...] | None = None


def _compile_face_only(compile_fn: CompileFacesFn, target_face: str) -> CompileFacesFn:
    """Restrict a per-face lowering function to a single named face."""

    def _wrapped(
        faces: tuple[OracleFaceIR, ...],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        return tuple(
            compile_fn(
                (face,),
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )[0]
            if face.face_name == target_face
            else face
            for face in faces
        )

    return _wrapped


def _load_builtin_core_handlers() -> tuple[P2FaceHandler, ...]:
    """Load the core built-in face handlers in deterministic order."""
    from ..rules.bilbo_thief_in_the_night import (
        DEPENDENCIES as BILBO_DEPS,
        compile_bilbo_faces,
    )
    from ..rules.fblthp_lost_on_the_range import (
        DEPENDENCIES as FBLTHP_DEPS,
        compile_fblthp_faces,
    )
    from ..rules.invasion_of_gobakhan import (
        BACK_NAME as GOBAKHAN_BACK,
        END_STEP_DEPENDENCIES as GOBAKHAN_END_STEP_DEPS,
        ETB_DEPENDENCIES as GOBAKHAN_ETB_DEPS,
        FRONT_NAME as GOBAKHAN_FRONT,
        compile_invasion_of_gobakhan_faces,
    )
    from ..rules.kellan_the_kid import (
        DEPENDENCIES as KELLAN_DEPS,
        compile_kellan_faces,
    )
    from ..rules.master_warcraft import (
        DEPENDENCIES as MASTER_WARCRAFT_DEPS,
        compile_master_warcraft_faces,
    )
    from ..rules.memory_vampire import (
        DEPENDENCIES as MEMORY_VAMPIRE_DEPS,
        compile_memory_vampire_faces,
    )
    from ..rules.possibility_storm import (
        DEPENDENCIES as POSSIBILITY_STORM_DEPS,
        compile_possibility_storm_faces,
    )
    from ..rules.share_the_spoils import (
        DEPENDENCIES as SHARE_THE_SPOILS_DEPS,
        compile_share_the_spoils_faces,
    )

    return (
        P2FaceHandler(
            face_names=frozenset({"Bilbo, Thief in the Night"}),
            compile_fn=compile_bilbo_faces,
            source="builtin:bilbo_thief_in_the_night",
            required_capabilities=BILBO_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Kellan, the Kid"}),
            compile_fn=compile_kellan_faces,
            source="builtin:kellan_the_kid",
            required_capabilities=KELLAN_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Memory Vampire"}),
            compile_fn=compile_memory_vampire_faces,
            source="builtin:memory_vampire",
            required_capabilities=MEMORY_VAMPIRE_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Share the Spoils"}),
            compile_fn=compile_share_the_spoils_faces,
            source="builtin:share_the_spoils",
            required_capabilities=SHARE_THE_SPOILS_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Fblthp, Lost on the Range"}),
            compile_fn=compile_fblthp_faces,
            source="builtin:fblthp_lost_on_the_range",
            required_capabilities=FBLTHP_DEPS,
        ),
        # Split paired DFC faces into independent entries so handler-level
        # fail-closed capability gating never falsely blocks the other face.
        P2FaceHandler(
            face_names=frozenset({GOBAKHAN_FRONT}),
            compile_fn=_compile_face_only(compile_invasion_of_gobakhan_faces, GOBAKHAN_FRONT),
            source="builtin:invasion_of_gobakhan",
            required_capabilities=GOBAKHAN_ETB_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({GOBAKHAN_BACK}),
            compile_fn=_compile_face_only(compile_invasion_of_gobakhan_faces, GOBAKHAN_BACK),
            source="builtin:invasion_of_gobakhan",
            required_capabilities=GOBAKHAN_END_STEP_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Master Warcraft"}),
            compile_fn=compile_master_warcraft_faces,
            source="builtin:master_warcraft",
            required_capabilities=MASTER_WARCRAFT_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Possibility Storm"}),
            compile_fn=compile_possibility_storm_faces,
            source="builtin:possibility_storm",
            required_capabilities=POSSIBILITY_STORM_DEPS,
        ),
    )


def _load_builtin_combat_and_trigger_handlers() -> tuple[P2FaceHandler, ...]:
    """Load combat, trigger, and non-lowerable specialized built-in face handlers."""
    from ..rules.balor import DEPENDENCIES as BALOR_DEPS
    from ..rules.descendants_fury import DEPENDENCIES as DESCENDANTS_FURY_DEPS
    from ..rules.floating_shield import DEPENDENCIES as FLOATING_SHIELD_DEPS
    from ..rules.mishra_claimed_by_gix import (
        DEPENDENCIES as MISHRA_DEPS,
        SOURCE_NAME as MISHRA_NAME,
    )
    from ..rules.quakebringer import DEPENDENCIES as QUAKEBRINGER_DEPS
    from ..rules.redoubled_stormsinger import (
        DEPENDENCIES as REDOUBLED_STORMSINGER_DEPS,
        SOURCE_NAME as REDOUBLED_STORMSINGER_NAME,
    )
    from ..rules.wand_of_wonder import DEPENDENCIES as WAND_OF_WONDER_DEPS
    from .balor import compile_balor_faces
    from .descendants_fury import compile_descendants_fury_faces
    from .floating_shield import compile_floating_shield_faces
    from .mishra_claimed_by_gix import compile_mishra_claimed_by_gix_faces
    from .quakebringer import compile_quakebringer_faces
    from .redoubled_stormsinger import compile_redoubled_stormsinger_faces
    from .wand_of_wonder import compile_wand_of_wonder_faces

    return (
        P2FaceHandler(
            face_names=frozenset({"Balor"}),
            compile_fn=compile_balor_faces,
            source="builtin:balor",
            required_capabilities=BALOR_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({MISHRA_NAME}),
            compile_fn=compile_mishra_claimed_by_gix_faces,
            source="builtin:mishra_claimed_by_gix",
            required_capabilities=MISHRA_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({REDOUBLED_STORMSINGER_NAME}),
            compile_fn=compile_redoubled_stormsinger_faces,
            source="builtin:redoubled_stormsinger",
            required_capabilities=REDOUBLED_STORMSINGER_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Wand of Wonder"}),
            compile_fn=compile_wand_of_wonder_faces,
            source="builtin:wand_of_wonder",
            required_capabilities=WAND_OF_WONDER_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Quakebringer"}),
            compile_fn=compile_quakebringer_faces,
            source="builtin:quakebringer",
            required_capabilities=QUAKEBRINGER_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Floating Shield"}),
            compile_fn=compile_floating_shield_faces,
            source="builtin:floating_shield",
            required_capabilities=FLOATING_SHIELD_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({"Descendants' Fury"}),
            compile_fn=compile_descendants_fury_faces,
            source="builtin:descendants_fury",
            required_capabilities=DESCENDANTS_FURY_DEPS,
        ),
    )


def _load_builtin_transform_and_copy_handlers() -> tuple[P2FaceHandler, ...]:
    """Load transform, clone, and copy-effect built-in face handlers."""
    from ..rules.ashling_the_limitless import (
        ASHLING_NAME,
        DEPENDENCIES as ASHLING_DEPS,
    )
    from ..rules.kinetic_ooze import DEPENDENCIES as KINETIC_OOZE_DEPS
    from ..rules.lazav_dimir_mastermind import (
        DEPENDENCIES as LAZAV_DEPS,
        LAZAV_NAME,
    )
    from ..rules.thousand_moons_smithy import (
        BACK_FACE as SMITHY_BACK,
        DEPENDENCIES as SMITHY_FRONT_DEPS,
        DEPENDENCIES_BACK as SMITHY_BACK_DEPS,
        FRONT_FACE as SMITHY_FRONT,
    )
    from ..rules.unbound_flourishing import (
        DEPENDENCIES as UNBOUND_FLOURISHING_DEPS,
        UNBOUND_NAME,
    )
    from .ashling_the_limitless import compile_ashling_the_limitless_faces
    from .kinetic_ooze import compile_kinetic_ooze_faces
    from .lazav_dimir_mastermind import compile_lazav_dimir_mastermind_faces
    from .thousand_moons_smithy import compile_thousand_moons_smithy_faces
    from .unbound_flourishing import compile_unbound_flourishing_faces

    return (
        P2FaceHandler(
            face_names=frozenset({"Kinetic Ooze"}),
            compile_fn=compile_kinetic_ooze_faces,
            source="builtin:kinetic_ooze",
            required_capabilities=KINETIC_OOZE_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({LAZAV_NAME}),
            compile_fn=compile_lazav_dimir_mastermind_faces,
            source="builtin:lazav_dimir_mastermind",
            required_capabilities=LAZAV_DEPS,
        ),
        # Split paired DFC faces into independent entries so handler-level
        # fail-closed capability gating never falsely blocks the other face.
        P2FaceHandler(
            face_names=frozenset({SMITHY_FRONT}),
            compile_fn=_compile_face_only(compile_thousand_moons_smithy_faces, SMITHY_FRONT),
            source="builtin:thousand_moons_smithy",
            required_capabilities=SMITHY_FRONT_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({SMITHY_BACK}),
            compile_fn=_compile_face_only(compile_thousand_moons_smithy_faces, SMITHY_BACK),
            source="builtin:thousand_moons_smithy",
            required_capabilities=SMITHY_BACK_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({ASHLING_NAME}),
            compile_fn=compile_ashling_the_limitless_faces,
            source="builtin:ashling_the_limitless",
            required_capabilities=ASHLING_DEPS,
        ),
        P2FaceHandler(
            face_names=frozenset({UNBOUND_NAME}),
            compile_fn=compile_unbound_flourishing_faces,
            source="builtin:unbound_flourishing",
            required_capabilities=UNBOUND_FLOURISHING_DEPS,
        ),
    )


def _load_builtin_face_handlers() -> tuple[P2FaceHandler, ...]:
    """Lazily load built-in rule-module face handlers in deterministic order."""
    global _BUILTIN_FACE_HANDLERS_CACHE
    if _BUILTIN_FACE_HANDLERS_CACHE is not None:
        return _BUILTIN_FACE_HANDLERS_CACHE

    from .sector_abilities import sector_face_handler

    _BUILTIN_FACE_HANDLERS_CACHE = (
        sector_face_handler("Space Beleren"),
        *_load_builtin_core_handlers(),
        *_load_builtin_combat_and_trigger_handlers(),
        *_load_builtin_transform_and_copy_handlers(),
    )
    return _BUILTIN_FACE_HANDLERS_CACHE


def _build_spec_capability_index(spec_handlers: Sequence[P2FaceHandler]) -> _SpecCapabilityIndex:
    buckets: dict[str, set[str]] = {}
    for handler in spec_handlers:
        # The printed-name lookup is a runtime affordance. Recognition alone supplies none.
        if handler.recognition_profiles or not handler.required_capabilities:
            continue
        for face_name in handler.face_names:
            buckets.setdefault(face_name, set()).update(handler.required_capabilities)
    return {face_name: frozenset(caps) for face_name, caps in buckets.items()}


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


_STOCK_STAT = os.stat
_MATCH_FACE_STAMPS = getattr(_native, "face_source_stamps_match", None)


def _stamps_match(file_fp: tuple[_FileStamp, ...]) -> bool:
    # Avoid releasing and reacquiring the GIL once per handler during deck
    # compilation. Keep the original stat reader for overrides and reparse points.
    if (_MATCH_FACE_STAMPS is not None and os.stat is _STOCK_STAT
            and _MATCH_FACE_STAMPS(file_fp) is True):
        return True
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


def _default_wire_module_path(source: str) -> Path | None:
    """Return the resolved default-dir wire module path when ``source`` matches an active module."""
    if not source.startswith("p2_wire_") or source in _EXCLUDED_MODULE_STEMS:
        return None
    if "/" in source or "\\" in source or ".." in source:
        return None
    candidate = (_COMPILER_DIR / f"{source}.py").resolve()
    if candidate.parent != _COMPILER_DIR or not candidate.is_file():
        return None
    mod = sys.modules.get(f"quorune.compiler.{source}")
    mod_file = getattr(mod, "__file__", None)
    if not mod_file:
        return None
    try:
        if Path(mod_file).resolve() != candidate:
            return None
    except OSError:
        return None
    return candidate


def register_face_handler(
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
        active = _ACTIVE_DISCOVERY_MODULE
        if active is not None:
            active_path, active_stem, is_default_dir, active_handlers = active
            if is_default_dir and source is not None and source != active_stem:
                other_path = _default_wire_module_path(source)
                if other_path is not None and other_path != active_path:
                    handler = P2FaceHandler(
                        face_names=norm_faces,
                        compile_fn=fn,
                        source=source,
                        required_capabilities=norm_caps,
                    )
                    bucket = _MODULE_DECORATOR_HANDLERS.setdefault(other_path, [])
                    _validate_no_collisions((*bucket, handler))
                    bucket.append(handler)
                    return fn
            resolved_source = (
                source or getattr(fn, "__module__", None) or active_stem
                if is_default_dir
                else active_stem
            )
            handler = P2FaceHandler(
                face_names=norm_faces,
                compile_fn=fn,
                source=resolved_source,
                required_capabilities=norm_caps,
            )
            _validate_no_collisions((*active_handlers, handler))
            active_handlers.append(handler)
            return fn

        if source is not None:
            wire_path = _default_wire_module_path(source)
            if wire_path is not None:
                handler = P2FaceHandler(
                    face_names=norm_faces,
                    compile_fn=fn,
                    source=source,
                    required_capabilities=norm_caps,
                )
                bucket = _MODULE_DECORATOR_HANDLERS.setdefault(wire_path, [])
                _validate_no_collisions((*bucket, handler))
                bucket.append(handler)
                return fn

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


def clear_manual_face_handlers() -> None:
    """Clear manually registered handlers (for isolated unit tests)."""
    _MANUAL_HANDLERS.clear()


def reset_face_registry_cache() -> None:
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
) -> tuple[tuple[P2FaceHandler, ...], _FaceIndex, _SpecCapabilityIndex]:
    target_dir = _COMPILER_DIR if search_dir is None else Path(search_dir).resolve()
    specs_dir = target_dir / _SPECS_SUBDIR
    dir_stamps = (_stat_stamp(target_dir), _stat_stamp(specs_dir))

    cached = None if refresh else _DISCOVERED_CACHE.get(target_dir)
    if cached is not None:
        cached_fp, discovered, face_index, spec_caps = cached
        if (
            cached_fp[0] == dir_stamps[0]
            and cached_fp[1] == dir_stamps[1]
            and _stamps_match(cached_fp[2])
        ):
            return discovered, face_index, spec_caps

    is_default_dir = target_dir == _COMPILER_DIR
    module_paths = (
        tuple(
            sorted(
                (p for p in target_dir.glob(_MODULE_GLOB) if p.stem not in _EXCLUDED_MODULE_STEMS),
                key=lambda p: p.stem,
            )
        )
        if dir_stamps[0] is not None
        else ()
    )
    spec_paths = (
        tuple(sorted(specs_dir.glob(_SPEC_GLOB), key=lambda p: p.stem))
        if dir_stamps[1] is not None and specs_dir.is_dir()
        else ()
    )

    global _ACTIVE_DISCOVERY_MODULE
    collected: list[P2FaceHandler] = []
    if is_default_dir:
        collected.extend(_load_builtin_face_handlers())
    prev_discovery = _ACTIVE_DISCOVERY_MODULE
    for path in module_paths:
        resolved_path = path.resolve()
        module_handlers: list[P2FaceHandler] = []
        _ACTIVE_DISCOVERY_MODULE = (resolved_path, path.stem, is_default_dir, module_handlers)
        try:
            module = _load_module_from_path(path, is_default_dir=is_default_dir)
        finally:
            _ACTIVE_DISCOVERY_MODULE = prev_discovery
        explicit = _extract_module_handlers(module, source=path.stem)
        collected.extend(explicit)
        if is_default_dir and module_handlers:
            _MODULE_DECORATOR_HANDLERS[resolved_path] = list(module_handlers)
        if not explicit:
            if is_default_dir:
                collected.extend(_MODULE_DECORATOR_HANDLERS.get(resolved_path, ()))
            elif module_handlers:
                collected.extend(module_handlers)
    spec_handlers: tuple[P2FaceHandler, ...] = ()
    if spec_paths:
        from .p2_wire_specs import load_face_spec_handlers

        spec_handlers = load_face_spec_handlers(specs_dir, existing_handlers=collected)
        collected.extend(spec_handlers)
    discovered = _validate_no_collisions(collected)
    face_index = _build_face_index(discovered)
    spec_caps = _build_spec_capability_index(spec_handlers)
    file_stamps = _file_stamps((*module_paths, *spec_paths))
    if file_stamps is not None:
        _DISCOVERED_CACHE[target_dir] = (
            (dir_stamps[0], dir_stamps[1], file_stamps),
            discovered,
            face_index,
            spec_caps,
        )
    else:
        _DISCOVERED_CACHE.pop(target_dir, None)
    return discovered, face_index, spec_caps


def lookup_spec_capabilities(
    name: str,
    *,
    search_dir: Path | None = None,
) -> frozenset[str]:
    """Return declared capability dependencies for a card or face name from loaded JSON specs."""
    if not isinstance(name, str) or not name:
        return frozenset()
    if search_dir is None:
        from ..characteristic_read_frames import read_default_spec_capability_index

        cached = _DISCOVERED_CACHE.get(_COMPILER_DIR)
        spec_caps = read_default_spec_capability_index(
            cached[3] if cached is not None else None, lambda: _discover_with_index()[2],
        )
    else:
        _, _, spec_caps = _discover_with_index(search_dir=search_dir)
    direct = spec_caps.get(name)
    if direct is not None:
        return direct
    if " // " in name:
        merged: set[str] = set()
        for part in name.split(" // "):
            part_caps = spec_caps.get(part.strip())
            if part_caps:
                merged.update(part_caps)
        if merged:
            return frozenset(merged)
    return frozenset()


def discover_face_handlers(
    search_dir: Path | None = None,
    *,
    refresh: bool = False,
    include_manual: bool = True,
) -> tuple[P2FaceHandler, ...]:
    """Discover and return registered face handlers in deterministic order."""
    discovered, _, _ = _discover_with_index(search_dir=search_dir, refresh=refresh)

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


def dispatch_face_handlers(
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
        active_handlers, face_index, _ = _discover_with_index()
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
        active_handlers = discover_face_handlers() if handlers is None else tuple(handlers)
        if not active_handlers:
            return faces
        face_names = {face.face_name for face in faces}
        matching = [h for h in active_handlers if face_names & h.face_names]
        if not matching:
            return faces

    expected_names = tuple(face.face_name for face in faces)
    current = faces
    for handler in matching:
        if handler.recognition_profiles and capability_profile not in handler.recognition_profiles:
            continue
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
        reconciled: list[OracleFaceIR] = []
        for prev, face in zip(current, result_tuple):
            blocked_spans = {
                r.span for r in prev.residuals if r.kind == "dependency_contract" and r.material
            }
            if (
                blocked_spans
                and len(prev.nodes) == len(face.nodes)
                and any(
                    old.lowerable and old.template_id and old.span in blocked_spans and new != old
                    for old, new in zip(prev.nodes, face.nodes)
                )
            ):
                reconciled.append(prev)
            else:
                reconciled.append(face)
        result_tuple = tuple(reconciled)
        handled_faces = tuple(
            face for prev, face in zip(current, result_tuple)
            if not (prev.exact and not prev.residuals and face == prev)
        )
        if not handled_faces:
            current = result_tuple
            continue
        enforced = _enforce_required_capabilities_fail_closed(
            handled_faces,
            handler=handler,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        enforced_by_name = {face.face_name: face for face in enforced}
        current = tuple(enforced_by_name.get(face.face_name, face) for face in result_tuple)
    return current


_OP_SUPPORT_GATE_PREFIXES = ("ashling-the-limitless-", "unbound-flourishing-")


def enforce_supported_effect_ops(faces: tuple[OracleFaceIR, ...]) -> tuple[OracleFaceIR, ...]:
    """Fail closed when gated handler nodes emit unregistered semantic effect ops."""
    if not any(
        node.lowerable
        and node.template_id
        and node.template_id.startswith(_OP_SUPPORT_GATE_PREFIXES)
        for face in faces
        for node in face.nodes
    ):
        return faces

    from dataclasses import replace as _replace
    from ..semantic_choices.defaults import default_semantic_choice_registry
    from ..semantic_runtime import default_semantic_handler_registry
    from ..semantics import VALID_EFFECT_OPERATIONS

    choice_ops = frozenset(default_semantic_choice_registry().operations)
    handler_registry = default_semantic_handler_registry()

    def _op_supported(op: str) -> bool:
        return (
            not op
            or op in VALID_EFFECT_OPERATIONS
            or op in choice_ops
            or bool(handler_registry.describe(op))
        )

    gated_faces: list[OracleFaceIR] = []
    for face in faces:
        changed = False
        new_nodes = []
        for node in face.nodes:
            if (
                node.lowerable
                and node.template_id
                and node.template_id.startswith(_OP_SUPPORT_GATE_PREFIXES)
            ):
                ops = [
                    str(eff.get("op") or "")
                    for eff in node.effects
                    if isinstance(eff, dict)
                ]
                if any(not _op_supported(op) for op in ops):
                    new_nodes.append(_replace(node, lowerable=False, exact=False))
                    changed = True
                    continue
            new_nodes.append(node)
        gated_faces.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=face.residuals,
            )
            if changed
            else face
        )
    return tuple(gated_faces)


FaceHandler = P2FaceHandler
register_p2_face_handler = register_face_handler
clear_manual_p2_face_handlers = clear_manual_face_handlers
reset_p2_face_registry_cache = reset_face_registry_cache
discover_p2_face_handlers = discover_face_handlers
dispatch_p2_face_handlers = dispatch_face_handlers

__all__ = [
    "FaceHandler",
    "P2FaceHandler",
    "clear_manual_face_handlers",
    "clear_manual_p2_face_handlers",
    "discover_face_handlers",
    "discover_p2_face_handlers",
    "dispatch_face_handlers",
    "dispatch_p2_face_handlers",
    "enforce_supported_effect_ops",
    "lookup_spec_capabilities",
    "register_face_handler",
    "register_p2_face_handler",
    "reset_face_registry_cache",
    "reset_p2_face_registry_cache",
]
