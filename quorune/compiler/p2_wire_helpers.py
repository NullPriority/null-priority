"""Canonical helpers for P2 auto-discovered face-handler wiring modules.

Collapses the boilerplate repeated across ``quorune/compiler/p2_wire_*.py`` into a
minimal, typed, strictly fail-closed API:

- ``normalize_line(text)`` — whitespace-collapsed, casefolded line normalization.
- ``NodeWireSpec`` — frozen declarative spec describing one residual node rewrite,
  its matcher(s), output IR fields, and required ``capability_deps``.
- ``rewrite_residual_nodes(...)`` — rewrites matching residual nodes on a face
  under ``explicit_capabilities_gate`` while preserving already-``exact`` nodes
  (and unmatched sibling nodes/residuals) untouched.
- ``build_face_handler(...)`` — constructs a ``FaceHandler`` whose handler-level
  ``required_capabilities`` always cover the union of all node ``capability_deps``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, OracleResidual, SourceSpan, append_residual
from .p2_face_registry import FaceHandler

MatcherFn = Callable[[OracleNode, Any], bool]

VALID_PRESERVE_FIELDS: frozenset[str] = frozenset(
    {
        "active_zone",
        "cost",
        "event",
        "event_condition",
        "handlers",
        "kind",
        "linked_static_paragraph",
        "mechanics",
        "runtime_coverage",
        "target_schema",
        "trigger_limit",
    }
)


def normalize_line(text: str) -> str:
    """Collapse internal whitespace and casefold ``text`` for stable node matching."""
    return " ".join(text.split()).casefold()


def _require_non_empty_str(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string, got {value!r}")
    return value.strip()


def _normalize_str_tuple(
    values: Iterable[str],
    *,
    field_name: str,
    require_non_empty: bool = False,
    dedupe_sorted: bool = False,
) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Iterable):
        raise TypeError(f"{field_name} must be an iterable of strings, got {type(values).__name__}")
    items: list[str] = []
    for raw in values:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"{field_name} entries must be non-empty strings, got {raw!r}")
        items.append(raw.strip())
    if require_non_empty and not items:
        raise ValueError(f"{field_name} must be non-empty")
    if dedupe_sorted:
        return tuple(sorted(set(items)))
    return tuple(items)


def _normalize_mapping_tuple(
    values: Iterable[Mapping[str, Any]],
    *,
    field_name: str,
) -> tuple[Mapping[str, Any], ...]:
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Iterable):
        raise TypeError(f"{field_name} must be an iterable of mappings, got {type(values).__name__}")
    items: list[dict[str, Any]] = []
    for raw in values:
        if not isinstance(raw, Mapping):
            raise TypeError(f"{field_name} entries must be mappings, got {type(raw).__name__}")
        items.append(dict(raw))
    return tuple(items)


@dataclass(frozen=True, slots=True)
class NodeWireSpec:
    """Declarative rewrite specification for one residual ``OracleNode``."""

    kind: str
    active_zone: str
    event: str | None
    template_id: str
    effects: tuple[Mapping[str, Any], ...]
    capability_deps: tuple[str, ...]
    reason: str
    mechanics: tuple[str, ...] = ()
    lowerable: bool = False
    # Matching constraints (all supplied constraints must hold).
    exact_text: str | None = None
    exact_material: str | None = None
    startswith: str | None = None
    contains: str | None = None
    regex: str | None = None
    expected_event: str | None = None
    node_index: int | None = None
    node_id: str | None = None
    matcher: MatcherFn | None = None
    # Optional OracleNode metadata overrides.
    cost: Mapping[str, Any] | None = None
    target_schema: Mapping[str, Any] | None = None
    event_condition: Mapping[str, Any] | None = None
    handlers: tuple[Mapping[str, Any], ...] = ()
    trigger_limit: Mapping[str, Any] | None = None
    runtime_coverage: tuple[str, ...] = ()
    linked_static_paragraph: str | None = None
    # Field names preserved from the incoming OracleNode when spec leaves them None/empty.
    preserve_fields: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", _require_non_empty_str(self.kind, field_name="kind"))
        object.__setattr__(
            self,
            "active_zone",
            _require_non_empty_str(self.active_zone, field_name="active_zone"),
        )
        if self.event is not None:
            object.__setattr__(
                self, "event", _require_non_empty_str(self.event, field_name="event")
            )
        object.__setattr__(
            self,
            "template_id",
            _require_non_empty_str(self.template_id, field_name="template_id"),
        )
        object.__setattr__(
            self, "reason", _require_non_empty_str(self.reason, field_name="reason")
        )
        if not isinstance(self.lowerable, bool):
            raise TypeError(f"lowerable must be a bool, got {type(self.lowerable).__name__}")

        norm_effects = _normalize_mapping_tuple(self.effects, field_name="effects")
        object.__setattr__(self, "effects", norm_effects)

        object.__setattr__(
            self,
            "capability_deps",
            _normalize_str_tuple(
                self.capability_deps,
                field_name="capability_deps",
                require_non_empty=True,
                dedupe_sorted=True,
            ),
        )
        object.__setattr__(
            self,
            "mechanics",
            _normalize_str_tuple(self.mechanics, field_name="mechanics"),
        )
        object.__setattr__(
            self,
            "runtime_coverage",
            _normalize_str_tuple(self.runtime_coverage, field_name="runtime_coverage"),
        )
        object.__setattr__(
            self,
            "handlers",
            _normalize_mapping_tuple(self.handlers, field_name="handlers"),
        )

        if self.node_index is not None:
            if isinstance(self.node_index, bool) or not isinstance(self.node_index, int):
                raise TypeError(f"node_index must be an int, got {type(self.node_index).__name__}")
            if self.node_index < 0:
                raise ValueError(f"node_index must be >= 0, got {self.node_index}")
        if self.node_id is not None:
            object.__setattr__(
                self, "node_id", _require_non_empty_str(self.node_id, field_name="node_id")
            )
        if self.expected_event is not None:
            object.__setattr__(
                self,
                "expected_event",
                _require_non_empty_str(self.expected_event, field_name="expected_event"),
            )
        if self.exact_text is not None:
            object.__setattr__(
                self, "exact_text", _require_non_empty_str(self.exact_text, field_name="exact_text")
            )
        if self.exact_material is not None:
            object.__setattr__(
                self,
                "exact_material",
                _require_non_empty_str(self.exact_material, field_name="exact_material"),
            )
        if self.startswith is not None:
            object.__setattr__(
                self, "startswith", _require_non_empty_str(self.startswith, field_name="startswith")
            )
        if self.contains is not None:
            object.__setattr__(
                self, "contains", _require_non_empty_str(self.contains, field_name="contains")
            )
        if self.regex is not None:
            pattern = _require_non_empty_str(self.regex, field_name="regex")
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(f"Invalid regex matcher {pattern!r}: {exc}") from exc
            object.__setattr__(self, "regex", pattern)
        if self.matcher is not None and not callable(self.matcher):
            raise TypeError(f"matcher must be callable, got {type(self.matcher).__name__}")

        if not any(
            (
                self.exact_text is not None,
                self.exact_material is not None,
                self.startswith is not None,
                self.contains is not None,
                self.regex is not None,
                self.node_index is not None,
                self.node_id is not None,
                self.matcher is not None,
            )
        ):
            raise ValueError(
                f"NodeWireSpec {self.template_id!r} requires at least one matching constraint"
            )

        for map_field in ("cost", "target_schema", "event_condition", "trigger_limit"):
            val = getattr(self, map_field)
            if val is not None:
                if not isinstance(val, Mapping):
                    raise TypeError(
                        f"{map_field} must be a mapping or None, got {type(val).__name__}"
                    )
                object.__setattr__(self, map_field, dict(val))
        if self.linked_static_paragraph is not None:
            object.__setattr__(
                self,
                "linked_static_paragraph",
                _require_non_empty_str(
                    self.linked_static_paragraph, field_name="linked_static_paragraph"
                ),
            )

        preserve = frozenset(
            _normalize_str_tuple(self.preserve_fields, field_name="preserve_fields")
        )
        unknown_preserve = preserve - VALID_PRESERVE_FIELDS
        if unknown_preserve:
            raise ValueError(
                f"Unknown preserve_fields entries: {sorted(unknown_preserve)!r}"
            )
        object.__setattr__(self, "preserve_fields", preserve)

    def matches(self, node: OracleNode, material_line_for: Any, *, index: int | None = None) -> bool:
        """Return ``True`` when ``node`` satisfies every constraint on this spec."""
        if self.node_index is not None and index is not None and index != self.node_index:
            return False
        if self.node_id is not None and node.node_id != self.node_id:
            return False
        if self.expected_event is not None and node.event != self.expected_event:
            return False

        needs_material = any(
            (
                self.exact_text is not None,
                self.exact_material is not None,
                self.startswith is not None,
                self.contains is not None,
                self.regex is not None,
            )
        )
        if needs_material:
            material_raw = material_line_for(node.text)
            material_norm = normalize_line(material_raw)
            if self.exact_text is not None:
                target = normalize_line(self.exact_text)
                if material_norm != target and normalize_line(node.text) != target:
                    return False
            if self.exact_material is not None:
                if material_norm != normalize_line(self.exact_material):
                    return False
            if self.startswith is not None:
                if not material_norm.startswith(normalize_line(self.startswith)):
                    return False
            if self.contains is not None:
                if normalize_line(self.contains) not in material_norm:
                    return False
            if self.regex is not None:
                if re.search(self.regex, material_raw, re.IGNORECASE) is None:
                    return False

        if self.matcher is not None and not self.matcher(node, material_line_for):
            return False
        return True


def _append_unique_residual(
    residuals: list[OracleResidual],
    *,
    kind: str,
    text: str,
    span: SourceSpan,
    reason: str,
    blockers: Sequence[str],
) -> str:
    """Append a residual without colliding with IDs preserved from untouched sibling nodes."""
    existing_ids = {res.residual_id for res in residuals}
    candidate = f"r{len(residuals) + 1}"
    if candidate not in existing_ids:
        return append_residual(
            residuals,
            kind=kind,
            text=text,
            span=span,
            reason=reason,
            blockers=blockers,
        )
    idx = 1
    while f"r{idx}" in existing_ids:
        idx += 1
    residual_id = f"r{idx}"
    residuals.append(
        OracleResidual(
            residual_id=residual_id,
            kind=kind,
            text=text,
            span=span,
            material=True,
            reason=reason,
            blockers=tuple(blockers),
        )
    )
    return residual_id


def _build_wired_node(
    face: OracleFaceIR,
    node: OracleNode,
    *,
    spec: NodeWireSpec,
    residuals: list[Any],
    capability_registry: Any,
    capability_profile: str,
) -> OracleNode:
    gate = explicit_capabilities_gate(
        spec.capability_deps,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    span = SourceSpan(node.span.start, node.span.end, node.span.line)
    text = face.oracle_text[span.start : span.end]
    blocked = (
        (
            _append_unique_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=spec.reason,
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )

    preserve = spec.preserve_fields

    def _pick_mapping(field: str) -> Mapping[str, Any] | None:
        val = getattr(spec, field)
        if val is not None:
            return dict(val)
        if field in preserve:
            existing = getattr(node, field)
            return dict(existing) if existing is not None else None
        return None

    mechanics = (
        spec.mechanics
        if spec.mechanics or "mechanics" not in preserve
        else node.mechanics
    )
    runtime_coverage = (
        spec.runtime_coverage
        if spec.runtime_coverage or "runtime_coverage" not in preserve
        else node.runtime_coverage
    )
    # Exact recognition alone cannot certify an unexecuted effect. Preserve
    # this distinction through CardProgram assembly, including mixed faces.
    if (
        spec.effects
        and (not spec.lowerable or spec.kind == "spell_effect")
        and "requires_effect_lowering" not in runtime_coverage
    ):
        runtime_coverage = (*runtime_coverage, "requires_effect_lowering")
    handlers = (
        tuple(dict(h) for h in spec.handlers)
        if spec.handlers or "handlers" not in preserve
        else tuple(dict(h) for h in node.handlers)
    )
    linked_static_paragraph = (
        spec.linked_static_paragraph
        if spec.linked_static_paragraph is not None or "linked_static_paragraph" not in preserve
        else node.linked_static_paragraph
    )
    kind = node.kind if "kind" in preserve else spec.kind
    active_zone = node.active_zone if "active_zone" in preserve else spec.active_zone
    event = node.event if "event" in preserve and spec.event is None else spec.event

    built = OracleNode(
        node_id=node.node_id,
        kind=kind,
        text=text,
        span=span,
        active_zone=active_zone,
        event=event,  # type: ignore[arg-type]
        lowerable=spec.lowerable,
        exact=not blocked,
        template_id=spec.template_id,
        cost=_pick_mapping("cost"),
        effects=tuple(dict(effect) for effect in spec.effects),
        handlers=handlers,
        target_schema=_pick_mapping("target_schema"),
        event_condition=_pick_mapping("event_condition"),
        trigger_limit=_pick_mapping("trigger_limit"),
        runtime_coverage=runtime_coverage,
        mechanics=mechanics,
        residual_ids=blocked,
        **gate.node_capabilities(),
        linked_static_paragraph=linked_static_paragraph,
    )
    # Static and replacement nodes marked lowerable without a handler or
    # generated static declaration cannot obtain a generated ability ID and
    # are silently dropped during composition unless marked for lowering
    # accounting (including zero-effect specs like Return the Past).
    if (
        built.kind in {"static_ability", "replacement_effect"}
        and built.lowerable
        and not built.handlers
        and "requires_effect_lowering" not in built.runtime_coverage
    ):
        from .program_generation import _generated_static_declaration

        if not _generated_static_declaration(built):
            built = OracleNode(
                node_id=built.node_id,
                kind=built.kind,
                text=built.text,
                span=built.span,
                active_zone=built.active_zone,
                event=built.event,
                lowerable=built.lowerable,
                exact=built.exact,
                template_id=built.template_id,
                cost=built.cost,
                effects=built.effects,
                handlers=built.handlers,
                target_schema=built.target_schema,
                event_condition=built.event_condition,
                trigger_limit=built.trigger_limit,
                runtime_coverage=(*built.runtime_coverage, "requires_effect_lowering"),
                mechanics=built.mechanics,
                residual_ids=built.residual_ids,
                capability_dependencies=built.capability_dependencies,
                capability_closure=built.capability_closure,
                capability_profile=built.capability_profile,
                capability_fingerprint=built.capability_fingerprint,
                linked_static_paragraph=built.linked_static_paragraph,
            )
    return built


def rewrite_residual_nodes(
    faces: Sequence[OracleFaceIR],
    *,
    face_name: str,
    node_specs: Sequence[NodeWireSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    expected_node_count: int | None = None,
    require_siblings_exact: bool = False,
    require_all_specs_matched: bool = True,
) -> tuple[OracleFaceIR, ...]:
    """Rewrite matching residual nodes on ``face_name`` while keeping exact nodes untouched.

    Each ``NodeWireSpec`` matches at most one non-exact node on a matching face.
    If ``require_siblings_exact=True`` and any unmatched sibling node is non-exact
    or carries residuals, the face is returned unchanged.
    If ``require_all_specs_matched=True`` and any spec fails to match a residual node,
    the face is returned unchanged.
    """
    specs = tuple(node_specs)
    if not specs:
        raise ValueError("rewrite_residual_nodes requires at least one NodeWireSpec")

    updated: list[OracleFaceIR] = []
    for face in faces:
        if face.face_name != face_name:
            updated.append(face)
            continue
        nodes = list(face.nodes)
        if expected_node_count is not None and len(nodes) != expected_node_count:
            updated.append(face)
            continue

        matched_by_index: dict[int, NodeWireSpec] = {}
        satisfied_exact_indices: set[int] = set()
        unmatched_spec = False
        for spec in specs:
            found_idx: int | None = None
            for idx, node in enumerate(nodes):
                if idx in matched_by_index or idx in satisfied_exact_indices:
                    continue
                if node.exact and not node.residual_ids:
                    continue
                if spec.matches(node, material_line_for, index=idx):
                    found_idx = idx
                    break
            if found_idx is None:
                # If a sibling node was already promoted to exact by an earlier pass,
                # treat this spec as satisfied without rewriting that exact node.
                exact_idx: int | None = None
                for idx, node in enumerate(nodes):
                    if idx in matched_by_index or idx in satisfied_exact_indices:
                        continue
                    if node.exact and not node.residual_ids and spec.matches(
                        node, material_line_for, index=idx
                    ):
                        exact_idx = idx
                        break
                if exact_idx is not None:
                    satisfied_exact_indices.add(exact_idx)
                else:
                    unmatched_spec = True
                    if require_all_specs_matched:
                        break
            else:
                matched_by_index[found_idx] = spec

        if (require_all_specs_matched and unmatched_spec) or not matched_by_index:
            updated.append(face)
            continue

        if require_siblings_exact and any(
            node.residual_ids or not node.exact
            for idx, node in enumerate(nodes)
            if idx not in matched_by_index
        ):
            updated.append(face)
            continue

        # Preserve any residuals belonging to untouched sibling nodes.
        preserved_residual_ids = {
            rid
            for idx, node in enumerate(nodes)
            if idx not in matched_by_index
            for rid in node.residual_ids
        }
        residuals: list[Any] = [
            res for res in face.residuals if res.residual_id in preserved_residual_ids
        ]

        new_nodes: list[OracleNode] = []
        for idx, node in enumerate(nodes):
            spec = matched_by_index.get(idx)
            if spec is None:
                new_nodes.append(node)
                continue
            new_nodes.append(
                _build_wired_node(
                    face,
                    node,
                    spec=spec,
                    residuals=residuals,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(new_nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


def build_face_handler(
    face_names: str | Iterable[str],
    specs: Sequence[NodeWireSpec],
    *,
    source: str = "manual",
    expected_node_count: int | None = None,
    require_siblings_exact: bool = False,
    require_all_specs_matched: bool = True,
    required_capabilities: Iterable[str] | None = None,
) -> FaceHandler:
    """Build a fail-closed ``FaceHandler`` backed by ``rewrite_residual_nodes``."""
    spec_tuple = tuple(specs)
    if not spec_tuple:
        raise ValueError("build_face_handler requires at least one NodeWireSpec")

    norm_faces = (
        frozenset({_require_non_empty_str(face_names, field_name="face_names")})
        if isinstance(face_names, str)
        else frozenset(
            _normalize_str_tuple(face_names, field_name="face_names", require_non_empty=True)
        )
    )
    spec_caps = {cap for spec in spec_tuple for cap in spec.capability_deps}
    extra_caps = (
        set(_normalize_str_tuple(required_capabilities, field_name="required_capabilities"))
        if required_capabilities is not None
        else set()
    )
    combined_caps = tuple(sorted(spec_caps | extra_caps))

    def _compile(
        faces: Sequence[OracleFaceIR],
        *,
        material_line_for: Any,
        capability_registry: Any,
        capability_profile: str,
    ) -> tuple[OracleFaceIR, ...]:
        current = tuple(faces)
        for face_name in sorted(norm_faces):
            current = rewrite_residual_nodes(
                current,
                face_name=face_name,
                node_specs=spec_tuple,
                material_line_for=material_line_for,
                capability_registry=capability_registry,
                capability_profile=capability_profile,
                expected_node_count=expected_node_count,
                require_siblings_exact=require_siblings_exact,
                require_all_specs_matched=require_all_specs_matched,
            )
        return current

    return FaceHandler(
        face_names=norm_faces,
        compile_fn=_compile,
        source=source,
        required_capabilities=combined_caps,
    )


__all__ = [
    "MatcherFn",
    "NodeWireSpec",
    "VALID_PRESERVE_FIELDS",
    "build_face_handler",
    "normalize_line",
    "rewrite_residual_nodes",
]
