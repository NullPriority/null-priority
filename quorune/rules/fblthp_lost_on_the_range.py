from __future__ import annotations

"""Isolated typed helpers for Fblthp, Lost on the Range (#108).

Oracle text:
    Ward {2}
    You may look at the top card of your library any time.
    The top card of your library has plot. The plot cost is equal to its mana cost.
    You may plot nonland cards from the top of your library.

This module makes zero edits to locked files and is ready to wire via the
minimal 1-2 line hooks documented in ``fblthp_hook_spec()``.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..cast_lifecycles import FixedCastLifecycleKind, FixedCastLifecycleSpec
from ..mana import parsed_cost
from ..replacement.immutable import FrozenMap
from .plot_cost_reduction import discounted_plot_requirements
from .staged_cast_lifecycles import PlotOrigin


FBLTHP_ORACLE_ID = "764f6412-c4ff-4eec-9a9d-870661f97f8b"
FBLTHP_NAME = "Fblthp, Lost on the Range"
FBLTHP_CAPABILITY = "library.action.top.plot_nonland_mana_cost"
FBLTHP_VISIBILITY_CAPABILITY = "library.visibility.top.static"
FBLTHP_HANDLER_ID = "permission.action.fblthp-top-plot.v1"
FBLTHP_TEMPLATE_ID = "creature-fblthp-top-plot-v1"
FBLTHP_PLOT_AUTHORITY_PREFIX = "fblthp:top-plot:"
FBLTHP_PLOT_ABILITY_ID = "ab1"
FBLTHP_PLOT_LINE_INDEX = 0
FBLTHP_GRANT_PLOT_TEXT = "The top card of your library has plot. The plot cost is equal to its mana cost."
FBLTHP_ALLOW_PLOT_TEXT = "You may plot nonland cards from the top of your library."
DEPENDENCIES = (
    FBLTHP_CAPABILITY,
    FBLTHP_VISIBILITY_CAPABILITY,
    "cost.modification.controller_plot_generic",
)


@dataclass(frozen=True, slots=True)
class FblthpSource:
    """One live, unphased battlefield Fblthp, Lost on the Range permanent."""

    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    controller: str


_COMPILED_FBLTHP_CACHE: dict[tuple[str, str | None], bool] = {}


def _is_fblthp_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        declared = annotations.get("semantic_capabilities")
        if isinstance(declared, (tuple, list, set, frozenset)) and FBLTHP_CAPABILITY in declared:
            return True
    record_fn = getattr(host, "card_record", None)
    record = record_fn(card) if callable(record_fn) else None
    if record is None:
        return False
    from ..oracle_ir import compile_oracle_card
    from .capabilities import load_default_capability_registry

    registry = load_default_capability_registry()
    oracle_id = getattr(record, "oracle_id", None)
    cache_key = (
        (oracle_id, getattr(registry, "evidence_fingerprint", None))
        if isinstance(oracle_id, str) and oracle_id
        else None
    )
    cached = _COMPILED_FBLTHP_CACHE.get(cache_key) if cache_key is not None else None
    if cached is not None:
        return cached
    ir = compile_oracle_card(
        record,
        capability_registry=registry,
        capability_profile="commander_review",
    )
    matched = any(
        node.exact and node.template_id == FBLTHP_TEMPLATE_ID
        for face in ir.faces
        for node in face.nodes
    )
    if cache_key is not None:
        _COMPILED_FBLTHP_CACHE[cache_key] = matched
    return matched


def find_active_fblthp_sources(host: Any, seat: str) -> tuple[FblthpSource, ...]:
    """Return every live, non-phased-out battlefield Fblthp controlled by ``seat``."""
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    sources: list[FblthpSource] = []
    for object_id in player.zones.get("battlefield", ()):
        card = host.state.cards.get(object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.controller != seat
            or not _is_fblthp_card(host, card)
        ):
            continue
        sources.append(
            FblthpSource(
                source_object_id=card.object_id,
                source_ref=card.ref,
                source_logical_object_id=card.logical_object_id,
                controller=card.controller,
            )
        )
    return tuple(sources)


def can_look_at_top_of_library(host: Any, seat: str) -> bool:
    """True when ``seat`` controls an active Fblthp granting top-of-library visibility."""
    return bool(find_active_fblthp_sources(host, seat))


def _card_type_line(host: Any, card: Any) -> str:
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        if isinstance(data, dict) and data.get("type_line"):
            return str(data["type_line"])
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        if record is not None and getattr(record, "type_line", None):
            return str(record.type_line)
    return str(getattr(card, "type_line", "") or "")


def _card_mana_cost(host: Any, card: Any) -> str:
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        if isinstance(data, dict) and data.get("mana_cost") is not None:
            return str(data["mana_cost"])
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        if record is not None and getattr(record, "mana_cost", None) is not None:
            return str(record.mana_cost)
    return str(getattr(card, "mana_cost", "") or "")


def is_top_nonland_library_card(host: Any, seat: str, card: Any) -> bool:
    """True iff ``card`` is the exact top card of ``seat``'s library and is nonland."""
    player = host.state.players.get(seat)
    if (
        player is None
        or not player.in_game
        or card is None
        or card.zone != "library"
        or card.owner != seat
        or not card.is_card_object
        or card.annotations.get("copy_overrides") is not None
    ):
        return False
    library = player.zones.get("library", ())
    if not library or library[-1] != card.object_id:
        return False
    type_line = _card_type_line(host, card)
    type_parts_fn = getattr(host, "_type_parts", None)
    if callable(type_parts_fn):
        types, _, _ = type_parts_fn(type_line)
        return "land" not in types
    primary = type_line.split("—", 1)[0].split("-", 1)[0].casefold()
    return "land" not in primary.split()


def fblthp_top_plot_origin(host: Any, seat: str, card: Any) -> PlotOrigin | None:
    """Return a trusted ``PlotOrigin`` for ``seat``'s top nonland library card."""
    sources = find_active_fblthp_sources(host, seat)
    if not sources or not is_top_nonland_library_card(host, seat, card):
        return None
    primary = min(sources, key=lambda row: row.source_logical_object_id)
    return PlotOrigin(
        actor=seat,
        incarnation=card.logical_object_id,
        zone="library",
        turn=host.state.turn_sequence,
        authority=f"{FBLTHP_PLOT_AUTHORITY_PREFIX}{primary.source_logical_object_id}",
    )


def fblthp_plot_cost_requirements(host: Any, seat: str, card: Any) -> dict[str, int] | None:
    """Compute the Plot cost requirements for ``card`` (equal to its mana cost)."""
    if fblthp_top_plot_origin(host, seat, card) is None:
        return None
    mana_cost_text = _card_mana_cost(host, card).strip()
    if not mana_cost_text:
        return None
    base = parsed_cost(mana_cost_text)
    return discounted_plot_requirements(host, seat, base)


def fblthp_top_plot_spec(host: Any, seat: str, card: Any) -> FixedCastLifecycleSpec | None:
    """Build a Plot ``FixedCastLifecycleSpec`` whose cost equals the card's mana cost."""
    if fblthp_top_plot_origin(host, seat, card) is None:
        return None
    mana_cost_text = _card_mana_cost(host, card).strip()
    if not mana_cost_text:
        return None
    base = parsed_cost(mana_cost_text)
    return FixedCastLifecycleSpec(
        ability_id=FBLTHP_PLOT_ABILITY_ID,
        line_index=FBLTHP_PLOT_LINE_INDEX,
        oracle_line=f"Plot {mana_cost_text}",
        kind=FixedCastLifecycleKind.PLOT,
        cost_text=mana_cost_text,
        mana_cost=FrozenMap(base),
        schema_version=3,
    )


def fblthp_hook_spec() -> dict[str, str]:
    """Exact minimal hooks needed to wire Fblthp, Lost on the Range into core files."""
    return {
        "quorune/rules/staged_cast_lifecycles.py": (
            "Add 'library' to _PLOT_ZONES and in _plot_origin fallback: "
            "return fblthp_top_plot_origin(host, seat, card) if card.zone == 'library' else None"
        ),
        "quorune/compiled_cast_lifecycles.py": (
            "In compiled_fixed_cast_lifecycle_specs (when card.zone == 'library'): "
            "append fblthp_top_plot_spec(host, card.owner, card) if not None."
        ),
        "quorune/semantic_runtime/action_permissions.py": (
            "In library_top_visibility: grant controller visibility when "
            "can_look_at_top_of_library(host, library_owner) is True."
        ),
        "quorune/permissions.py": (
            "No delegation change needed; existing _DELEGATED_PRIORITY already "
            "includes 'stage_cast_lifecycle'."
        ),
        "quorune/rules/casting/commit.py": (
            "No change needed for staging Plot itself (uses stage_cast_lifecycle special action); "
            "cast from exile already follows standard plotted-card cast rules."
        ),
    }


def compile_fblthp_faces(
    faces: tuple[Any, ...],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Fblthp, Lost on the Range top-plot static nodes under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != FBLTHP_NAME or len(nodes) != 4:
            updated.append(face)
            continue
        line2 = " ".join(material_line_for(nodes[2].text).split())
        line3 = " ".join(material_line_for(nodes[3].text).split())
        if (
            line2.casefold() != FBLTHP_GRANT_PLOT_TEXT.casefold()
            or line3.casefold() != FBLTHP_ALLOW_PLOT_TEXT.casefold()
        ):
            updated.append(face)
            continue
        if nodes[0].residual_ids or nodes[1].residual_ids:
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span2 = SourceSpan(nodes[2].span.start, nodes[2].span.end, nodes[2].span.line)
        text2 = face.oracle_text[span2.start:span2.end]
        blocked2 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text2,
                span=span2,
                reason="Fblthp requires top-of-library plot grant equal to mana cost.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        span3 = SourceSpan(nodes[3].span.start, nodes[3].span.end, nodes[3].span.line)
        text3 = face.oracle_text[span3.start:span3.end]
        blocked3 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text3,
                span=span3,
                reason="Fblthp requires plotting nonland cards from the top of the library.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        node2 = OracleNode(
            node_id=nodes[2].node_id,
            kind="static_ability",
            text=text2,
            span=span2,
            active_zone="battlefield",
            event="characteristics.evaluate",
            lowerable=True,
            exact=not blocked2,
            template_id=f"{FBLTHP_TEMPLATE_ID}-grant",
            effects=({"op": "grant_library_top_plot_mana_cost", "schema_version": 1},),
            mechanics=("fblthp-top-plot", "cr-702-170-plot"),
            residual_ids=blocked2,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        node3 = OracleNode(
            node_id=nodes[3].node_id,
            kind="static_ability",
            text=text3,
            span=span3,
            active_zone="battlefield",
            event="action.permission",
            lowerable=True,
            exact=not blocked3,
            template_id=FBLTHP_TEMPLATE_ID,
            effects=({"op": "allow_library_top_plot_nonland", "schema_version": 1},),
            mechanics=("fblthp-top-plot", "cr-702-170-plot"),
            residual_ids=blocked3,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], nodes[1], node2, node3),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)


__all__ = [
    "DEPENDENCIES",
    "FBLTHP_CAPABILITY",
    "FBLTHP_HANDLER_ID",
    "FBLTHP_NAME",
    "FBLTHP_ORACLE_ID",
    "FBLTHP_PLOT_ABILITY_ID",
    "FBLTHP_PLOT_AUTHORITY_PREFIX",
    "FBLTHP_TEMPLATE_ID",
    "FBLTHP_VISIBILITY_CAPABILITY",
    "FblthpSource",
    "can_look_at_top_of_library",
    "compile_fblthp_faces",
    "fblthp_hook_spec",
    "fblthp_plot_cost_requirements",
    "fblthp_top_plot_origin",
    "fblthp_top_plot_spec",
    "find_active_fblthp_sources",
    "is_top_nonland_library_card",
]
