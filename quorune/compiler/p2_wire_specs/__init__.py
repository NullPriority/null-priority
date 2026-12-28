"""Declarative JSON spec loader for ``quorune/compiler/p2_wire_specs/*.json``.

Validates every spec file fail-closed against schema version ``1`` and compiles
each entry into a standard ``FaceHandler`` backed by ``build_face_handler``
and ``rewrite_residual_nodes``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
import json
from pathlib import Path
from typing import Any

from ..p2_face_registry import FaceHandler
from ..p2_wire_helpers import NodeWireSpec, VALID_PRESERVE_FIELDS, build_face_handler

DEFAULT_SPECS_DIR = Path(__file__).resolve().parent
SPEC_SCHEMA_VERSION = 1
SPEC_GLOB = "*.json"

_TOP_LEVEL_REQUIRED = frozenset({"schema_version", "handlers"})
_TOP_LEVEL_ALLOWED = _TOP_LEVEL_REQUIRED

_HANDLER_REQUIRED = frozenset({"handler_id", "card_name", "face_name", "nodes"})
_HANDLER_OPTIONAL = frozenset(
    {
        "expected_node_count",
        "require_all_specs_matched",
        "recognition_profiles",
        "require_siblings_exact",
        "source",
    }
)
_HANDLER_ALLOWED = _HANDLER_REQUIRED | _HANDLER_OPTIONAL

_NODE_REQUIRED = frozenset(
    {
        "match",
        "kind",
        "active_zone",
        "template_id",
        "effects",
        "capability_deps",
        "reason",
    }
)
_NODE_OPTIONAL = frozenset(
    {
        "cost",
        "event",
        "event_condition",
        "expected_event",
        "handlers",
        "linked_static_paragraph",
        "lowerable",
        "mechanics",
        "node_id",
        "node_index",
        "preserve_fields",
        "runtime_coverage",
        "target_schema",
        "trigger_limit",
    }
)
_NODE_ALLOWED = _NODE_REQUIRED | _NODE_OPTIONAL

_MATCH_ALLOWED = frozenset({"equals", "exact_material", "startswith", "contains", "regex"})


def _check_keys(
    obj: Any,
    *,
    required: frozenset[str],
    allowed: frozenset[str],
    context: str,
) -> Mapping[str, Any]:
    if not isinstance(obj, Mapping):
        raise ValueError(f"{context} must be a JSON object, got {type(obj).__name__}")
    keys = set(obj.keys())
    unknown = sorted(keys - allowed)
    if unknown:
        raise ValueError(f"{context} has unknown key(s): {unknown!r}")
    missing = sorted(required - keys)
    if missing:
        raise ValueError(f"{context} is missing required key(s): {missing!r}")
    return obj


def _require_str(value: Any, *, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context} must be a non-empty string, got {value!r}")
    return value.strip()


def _require_optional_str(value: Any, *, context: str) -> str | None:
    if value is None:
        return None
    return _require_str(value, context=context)


def _require_bool(value: Any, *, context: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{context} must be a boolean, got {type(value).__name__}")
    return value


def _require_int(value: Any, *, context: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{context} must be an integer, got {type(value).__name__}")
    if value < minimum:
        raise ValueError(f"{context} must be >= {minimum}, got {value}")
    return value


def _require_str_list(
    value: Any,
    *,
    context: str,
    require_non_empty: bool = False,
) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be a JSON array of strings, got {type(value).__name__}")
    out = tuple(_require_str(item, context=f"{context}[{idx}]") for idx, item in enumerate(value))
    if require_non_empty and not out:
        raise ValueError(f"{context} must be a non-empty array of strings")
    return out


def _require_obj_list(
    value: Any,
    *,
    context: str,
    require_non_empty: bool = False,
) -> tuple[dict[str, Any], ...]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be a JSON array of objects, got {type(value).__name__}")
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(value):
        if not isinstance(item, Mapping):
            raise ValueError(
                f"{context}[{idx}] must be a JSON object, got {type(item).__name__}"
            )
        out.append(dict(item))
    if require_non_empty and not out:
        raise ValueError(f"{context} must be a non-empty array of objects")
    return tuple(out)


def _require_optional_obj(value: Any, *, context: str) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError(f"{context} must be a JSON object or null, got {type(value).__name__}")
    return dict(value)


def _parse_node_spec(raw: Any, *, context: str) -> NodeWireSpec:
    obj = _check_keys(raw, required=_NODE_REQUIRED, allowed=_NODE_ALLOWED, context=context)

    raw_match = obj["match"]
    match_obj = _check_keys(
        raw_match,
        required=frozenset(),
        allowed=_MATCH_ALLOWED,
        context=f"{context}.match",
    )
    if not match_obj:
        raise ValueError(
            f"{context}.match must specify at least one matcher key from "
            f"{sorted(_MATCH_ALLOWED)!r}"
        )

    exact_text = (
        _require_str(match_obj["equals"], context=f"{context}.match.equals")
        if "equals" in match_obj
        else None
    )
    exact_material = (
        _require_str(match_obj["exact_material"], context=f"{context}.match.exact_material")
        if "exact_material" in match_obj
        else None
    )
    startswith = (
        _require_str(match_obj["startswith"], context=f"{context}.match.startswith")
        if "startswith" in match_obj
        else None
    )
    contains = (
        _require_str(match_obj["contains"], context=f"{context}.match.contains")
        if "contains" in match_obj
        else None
    )
    regex = (
        _require_str(match_obj["regex"], context=f"{context}.match.regex")
        if "regex" in match_obj
        else None
    )

    capability_deps = _require_str_list(
        obj["capability_deps"],
        context=f"{context}.capability_deps",
        require_non_empty=True,
    )
    lowerable = (
        _require_bool(obj["lowerable"], context=f"{context}.lowerable")
        if "lowerable" in obj
        else False
    )
    preserve_fields = (
        frozenset(
            _require_str_list(obj["preserve_fields"], context=f"{context}.preserve_fields")
        )
        if "preserve_fields" in obj
        else frozenset()
    )
    unknown_preserve = sorted(preserve_fields - VALID_PRESERVE_FIELDS)
    if unknown_preserve:
        raise ValueError(f"{context}.preserve_fields has unknown entries: {unknown_preserve!r}")

    return NodeWireSpec(
        kind=_require_str(obj["kind"], context=f"{context}.kind"),
        active_zone=_require_str(obj["active_zone"], context=f"{context}.active_zone"),
        event=_require_optional_str(obj.get("event"), context=f"{context}.event"),
        template_id=_require_str(obj["template_id"], context=f"{context}.template_id"),
        effects=_require_obj_list(
            obj["effects"], context=f"{context}.effects", require_non_empty=False
        ),
        capability_deps=capability_deps,
        reason=_require_str(obj["reason"], context=f"{context}.reason"),
        mechanics=(
            _require_str_list(obj["mechanics"], context=f"{context}.mechanics")
            if "mechanics" in obj
            else ()
        ),
        lowerable=lowerable,
        exact_text=exact_text,
        exact_material=exact_material,
        startswith=startswith,
        contains=contains,
        regex=regex,
        expected_event=(
            _require_str(obj["expected_event"], context=f"{context}.expected_event")
            if "expected_event" in obj
            else None
        ),
        node_index=(
            _require_int(obj["node_index"], context=f"{context}.node_index", minimum=0)
            if "node_index" in obj
            else None
        ),
        node_id=(
            _require_str(obj["node_id"], context=f"{context}.node_id")
            if "node_id" in obj
            else None
        ),
        cost=(
            _require_optional_obj(obj["cost"], context=f"{context}.cost")
            if "cost" in obj
            else None
        ),
        target_schema=(
            _require_optional_obj(obj["target_schema"], context=f"{context}.target_schema")
            if "target_schema" in obj
            else None
        ),
        event_condition=(
            _require_optional_obj(obj["event_condition"], context=f"{context}.event_condition")
            if "event_condition" in obj
            else None
        ),
        handlers=(
            _require_obj_list(obj["handlers"], context=f"{context}.handlers")
            if "handlers" in obj
            else ()
        ),
        trigger_limit=(
            _require_optional_obj(obj["trigger_limit"], context=f"{context}.trigger_limit")
            if "trigger_limit" in obj
            else None
        ),
        runtime_coverage=(
            _require_str_list(obj["runtime_coverage"], context=f"{context}.runtime_coverage")
            if "runtime_coverage" in obj
            else ()
        ),
        linked_static_paragraph=(
            _require_optional_str(
                obj["linked_static_paragraph"],
                context=f"{context}.linked_static_paragraph",
            )
            if "linked_static_paragraph" in obj
            else None
        ),
        preserve_fields=preserve_fields,
    )


def _load_spec_file(
    path: Path,
    *,
    seen_handler_ids: dict[str, str],
    seen_card_names: dict[str, str],
    seen_face_names: dict[str, str],
    existing_face_owners: Mapping[str, str],
) -> list[FaceHandler]:
    raw_text = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in P2 wire spec {path.name!r}: {exc}") from exc

    top = _check_keys(
        payload,
        required=_TOP_LEVEL_REQUIRED,
        allowed=_TOP_LEVEL_ALLOWED,
        context=f"{path.name}",
    )
    version = _require_int(top["schema_version"], context=f"{path.name}.schema_version", minimum=1)
    if version != SPEC_SCHEMA_VERSION:
        raise ValueError(
            f"{path.name}.schema_version must be {SPEC_SCHEMA_VERSION}, got {version}"
        )

    raw_handlers = top["handlers"]
    if not isinstance(raw_handlers, list) or not raw_handlers:
        raise ValueError(f"{path.name}.handlers must be a non-empty JSON array")

    built: list[FaceHandler] = []
    for h_idx, raw_handler in enumerate(raw_handlers):
        h_ctx = f"{path.name}.handlers[{h_idx}]"
        h_obj = _check_keys(
            raw_handler,
            required=_HANDLER_REQUIRED,
            allowed=_HANDLER_ALLOWED,
            context=h_ctx,
        )
        handler_id = _require_str(h_obj["handler_id"], context=f"{h_ctx}.handler_id")
        card_name = _require_str(h_obj["card_name"], context=f"{h_ctx}.card_name")
        face_name = _require_str(h_obj["face_name"], context=f"{h_ctx}.face_name")
        source = (
            _require_str(h_obj["source"], context=f"{h_ctx}.source")
            if "source" in h_obj
            else f"p2_wire_specs.{path.stem}:{handler_id}"
        )

        if handler_id in seen_handler_ids:
            raise ValueError(
                f"Duplicate P2 wire spec handler_id {handler_id!r}: "
                f"{seen_handler_ids[handler_id]!r} vs {source!r}"
            )
        if card_name in seen_card_names:
            is_distinct_face = (
                " // " in card_name
                and face_name in {part.strip() for part in card_name.split(" // ")}
                and face_name not in seen_face_names
            )
            if not is_distinct_face:
                raise ValueError(
                    f"Duplicate P2 wire spec card_name {card_name!r}: "
                    f"{seen_card_names[card_name]!r} vs {source!r}"
                )
        if face_name in seen_face_names:
            raise ValueError(
                f"Duplicate P2 wire spec face_name {face_name!r}: "
                f"{seen_face_names[face_name]!r} vs {source!r}"
            )
        if face_name in existing_face_owners:
            raise ValueError(
                f"P2 wire spec face_name {face_name!r} ({source!r}) collides with "
                f"existing handler {existing_face_owners[face_name]!r}"
            )
        if card_name in existing_face_owners:
            raise ValueError(
                f"P2 wire spec card_name {card_name!r} ({source!r}) collides with "
                f"existing handler {existing_face_owners[card_name]!r}"
            )

        raw_nodes = h_obj["nodes"]
        if not isinstance(raw_nodes, list) or not raw_nodes:
            raise ValueError(f"{h_ctx}.nodes must be a non-empty JSON array")
        specs = tuple(
            _parse_node_spec(raw_node, context=f"{h_ctx}.nodes[{n_idx}]")
            for n_idx, raw_node in enumerate(raw_nodes)
        )

        expected_node_count = (
            _require_int(
                h_obj["expected_node_count"],
                context=f"{h_ctx}.expected_node_count",
                minimum=1,
            )
            if "expected_node_count" in h_obj
            else None
        )
        require_siblings_exact = (
            _require_bool(
                h_obj["require_siblings_exact"],
                context=f"{h_ctx}.require_siblings_exact",
            )
            if "require_siblings_exact" in h_obj
            else False
        )
        require_all_specs_matched = (
            _require_bool(
                h_obj["require_all_specs_matched"],
                context=f"{h_ctx}.require_all_specs_matched",
            )
            if "require_all_specs_matched" in h_obj
            else True
        )

        handler = build_face_handler(
            face_name,
            specs,
            source=source,
            expected_node_count=expected_node_count,
            require_siblings_exact=require_siblings_exact,
            require_all_specs_matched=require_all_specs_matched,
        )
        if "recognition_profiles" in h_obj:
            profiles = _require_str_list(
                h_obj["recognition_profiles"], context=f"{h_ctx}.recognition_profiles", require_non_empty=True,
            )
            if any(s.lowerable or not s.effects or s.handlers or "handlers" in s.preserve_fields for s in specs):
                raise ValueError(f"{h_ctx}: profile-limited recognition requires nonlowerable effects")
            handler = replace(handler, recognition_profiles=profiles)
        seen_handler_ids[handler_id] = source
        seen_card_names[card_name] = source
        seen_face_names[face_name] = source
        built.append(handler)
    return built


def load_face_spec_handlers(
    specs_dir: Path | None = None,
    *,
    existing_handlers: Iterable[FaceHandler] = (),
) -> tuple[FaceHandler, ...]:
    """Discover, validate, and compile ``*.json`` specs in deterministic sorted-stem order."""
    target_dir = DEFAULT_SPECS_DIR if specs_dir is None else Path(specs_dir).resolve()
    if not target_dir.is_dir():
        return ()
    spec_paths = tuple(sorted(target_dir.glob(SPEC_GLOB), key=lambda p: p.stem))
    if not spec_paths:
        return ()

    existing_face_owners: dict[str, str] = {}
    for handler in existing_handlers:
        for face_name in sorted(handler.face_names):
            existing_face_owners.setdefault(face_name, handler.source)

    seen_handler_ids: dict[str, str] = {}
    seen_card_names: dict[str, str] = {}
    seen_face_names: dict[str, str] = {}
    collected: list[FaceHandler] = []
    for path in spec_paths:
        collected.extend(
            _load_spec_file(
                path,
                seen_handler_ids=seen_handler_ids,
                seen_card_names=seen_card_names,
                seen_face_names=seen_face_names,
                existing_face_owners=existing_face_owners,
            )
        )
    return tuple(collected)


load_p2_wire_spec_handlers = load_face_spec_handlers

__all__ = [
    "DEFAULT_SPECS_DIR",
    "SPEC_GLOB",
    "SPEC_SCHEMA_VERSION",
    "load_face_spec_handlers",
    "load_p2_wire_spec_handlers",
]
