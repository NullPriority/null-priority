"""Shared internal helpers for the R-dup-1 rules module cluster.

Reuses ``quorune.rules.p2_common`` directly in callers for type-line parsing
and token normalization; this module holds only the card-lookup, active
battlefield source scanning, and capability-gated face compilation helpers
shared across the 7 modules in this cluster.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class GatedNodeSpec:
    """Declarative specification for one capability-gated ``OracleNode``."""

    index: int
    match_text: str
    kind: str
    active_zone: str
    event: str
    lowerable: bool
    template_id: str
    effects: tuple[dict[str, Any], ...]
    mechanics: tuple[str, ...]
    blocked_reason: str
    event_condition: dict[str, Any] | None = None
    target_schema: dict[str, Any] | None = None
    runtime_coverage: tuple[str, ...] = ()
    preserve_fields: frozenset[str] = frozenset()


def card_has_oracle_id(host: Any, card: Any, oracle_id: str) -> bool:
    """Return True if ``card`` or its host card record matches ``oracle_id``."""
    if getattr(card, "oracle_id", None) == oracle_id:
        return True
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        if record is not None and getattr(record, "oracle_id", None) == oracle_id:
            return True
    return False


def card_type_line(host: Any, card: Any) -> str:
    """Return ``card.type_line`` if non-blank, else ``host.card_record(card).type_line``."""
    type_line = getattr(card, "type_line", None)
    if isinstance(type_line, str) and type_line.strip():
        return type_line
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        rec_types = getattr(record, "type_line", None) if record is not None else None
        if isinstance(rec_types, str) and rec_types.strip():
            return rec_types
    return ""


def iter_active_battlefield_cards(
    host: Any,
    oracle_id: str,
    *,
    seat: str | None = None,
) -> Iterator[Any]:
    """Yield live, unphased battlefield cards matching ``oracle_id``."""
    players = getattr(host.state, "players", {})
    if seat is not None:
        player = players.get(seat)
        if player is None or not player.in_game:
            return
        for object_id in player.zones.get("battlefield", ()):
            card = host.state.cards.get(object_id)
            if (
                card is None
                or card.zone != "battlefield"
                or card.phased_out
                or card.controller != seat
                or not card_has_oracle_id(host, card, oracle_id)
            ):
                continue
            yield card
        return

    for player_seat in players:
        player = players[player_seat]
        if not player.in_game:
            continue
        for object_id in player.zones.get("battlefield", ()):
            card = host.state.cards.get(object_id)
            if card is None or card.zone != "battlefield" or card.phased_out:
                continue
            if not card_has_oracle_id(host, card, oracle_id):
                continue
            yield card


def compile_gated_faces(
    faces: Iterable[Any],
    *,
    face_name: str,
    expected_node_count: int,
    dependencies: Sequence[str],
    node_specs: Sequence[GatedNodeSpec],
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
    require_clean_node_indices: Sequence[int] = (),
) -> tuple[Any, ...]:
    """Lower matching ``OracleFaceIR`` nodes under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
    from ..compiler.p2_wire_helpers import VALID_PRESERVE_FIELDS

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or len(nodes) != expected_node_count:
            updated.append(face)
            continue
        if any(nodes[idx].residual_ids for idx in require_clean_node_indices):
            updated.append(face)
            continue
        if any(
            " ".join(material_line_for(nodes[spec.index].text).split()).casefold()
            != spec.match_text.casefold()
            for spec in node_specs
        ):
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        for spec in node_specs:
            orig = nodes[spec.index]
            span = SourceSpan(orig.span.start, orig.span.end, orig.span.line)
            text = face.oracle_text[span.start:span.end]
            blocked = (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=spec.blocked_reason,
                    blockers=gate.blockers,
                ),
            ) if gate.blockers else ()
            preserve = spec.preserve_fields
            unknown_preserve = preserve - VALID_PRESERVE_FIELDS
            if unknown_preserve:
                raise ValueError(
                    f"Unknown preserve_fields entries: {sorted(unknown_preserve)!r}"
                )

            def _pick_mapping(field: str, _orig: Any = orig, _spec: GatedNodeSpec = spec, _preserve: frozenset[str] = preserve) -> dict[str, Any] | None:
                val = getattr(_spec, field, None)
                if val is not None:
                    return dict(val)
                if field in _preserve:
                    existing = getattr(_orig, field)
                    return dict(existing) if existing is not None else None
                return None

            mechanics = (
                spec.mechanics
                if spec.mechanics or "mechanics" not in preserve
                else orig.mechanics
            )
            runtime_coverage = (
                spec.runtime_coverage
                if spec.runtime_coverage or "runtime_coverage" not in preserve
                else orig.runtime_coverage
            )
            if (
                spec.effects
                and (not spec.lowerable or spec.kind == "spell_effect")
                and "requires_effect_lowering" not in runtime_coverage
            ):
                runtime_coverage = (*runtime_coverage, "requires_effect_lowering")
            handlers = (
                tuple(dict(h) for h in orig.handlers)
                if "handlers" in preserve
                else ()
            )
            linked_static_paragraph = (
                orig.linked_static_paragraph
                if "linked_static_paragraph" in preserve
                else None
            )
            kind = orig.kind if "kind" in preserve else spec.kind
            active_zone = orig.active_zone if "active_zone" in preserve else spec.active_zone
            event = orig.event if "event" in preserve and spec.event is None else spec.event
            nodes[spec.index] = OracleNode(
                node_id=orig.node_id,
                kind=kind,
                text=text,
                span=span,
                active_zone=active_zone,
                event=event,
                cost=_pick_mapping("cost"),
                event_condition=_pick_mapping("event_condition"),
                target_schema=_pick_mapping("target_schema"),
                trigger_limit=_pick_mapping("trigger_limit"),
                handlers=handlers,
                lowerable=spec.lowerable,
                exact=not blocked,
                template_id=spec.template_id,
                effects=spec.effects,
                runtime_coverage=runtime_coverage,
                mechanics=mechanics,
                residual_ids=blocked,
                capability_dependencies=gate.capabilities,
                capability_closure=closure.reachable if closure else (),
                capability_profile=closure.profile if closure else None,
                capability_fingerprint=closure.fingerprint if closure else None,
                linked_static_paragraph=linked_static_paragraph,
            )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


__all__ = [
    "GatedNodeSpec",
    "card_has_oracle_id",
    "card_type_line",
    "compile_gated_faces",
    "iter_active_battlefield_cards",
]
