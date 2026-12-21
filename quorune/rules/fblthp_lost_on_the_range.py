from __future__ import annotations

"""Trusted source-bound Plot prices and permissions for the library top."""

from dataclasses import dataclass
from typing import Any

from ..cast_lifecycles import FixedCastLifecycleKind, FixedCastLifecycleSpec
from ..mana import ManaPlanError, parsed_cost
from ..replacement.immutable import FrozenMap
from .p2_common import primary_types
from .plot_cost_reduction import discounted_plot_requirements
from .staged_cast_lifecycles import PlotOrigin


FBLTHP_ORACLE_ID = "764f6412-c4ff-4eec-9a9d-870661f97f8b"
FBLTHP_NAME = "Fblthp, Lost on the Range"
FBLTHP_CAPABILITY = "library.action.top.plot_nonland_mana_cost"
FBLTHP_VISIBILITY_CAPABILITY = "library.visibility.top.static"
GRANT_HANDLER_ID = "permission.action.library-top-plot-mana-cost.v1"
FBLTHP_HANDLER_ID = "permission.action.fblthp-top-plot.v1"
FBLTHP_TEMPLATE_ID = "creature-fblthp-top-plot-v1"
FBLTHP_PLOT_AUTHORITY_PREFIX = "fblthp:top-plot:"
FBLTHP_PLOT_ABILITY_ID = "ab1"
FBLTHP_PLOT_LINE_INDEX = 0
FBLTHP_GRANT_PLOT_TEXT = "The top card of your library has plot. The plot cost is equal to its mana cost."
FBLTHP_ALLOW_PLOT_TEXT = "You may plot nonland cards from the top of your library."
# The Plot price modifier is a transitive prerequisite of the permission.
# Only an actual discount provider may declare the reduction handler directly.
DEPENDENCIES = (FBLTHP_CAPABILITY, FBLTHP_VISIBILITY_CAPABILITY)


@dataclass(frozen=True, slots=True)
class FblthpSource:
    """One live, unphased battlefield Fblthp, Lost on the Range permanent."""

    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    controller: str


def find_active_fblthp_sources(host: Any, seat: str) -> tuple[FblthpSource, ...]:
    """Require both current permissions on the same public source incarnation."""
    from ..semantic_runtime.action_permissions import (
        ACTION_PERMISSION_EVENT, ActionPermissionKind, controller_action_permissions,
    )

    if not any(FBLTHP_CAPABILITY in p.capability_dependencies
               for p in host.semantics.programs_for_event(ACTION_PERMISSION_EVENT)):
        return ()
    permissions = controller_action_permissions(host, seat)
    grants = {p.source_logical_object_id for p in permissions if p.kind is ActionPermissionKind.GRANT_TOP_PLOT}
    allowed = {p.source_logical_object_id for p in permissions if p.kind is ActionPermissionKind.ALLOW_TOP_PLOT}
    return tuple(
        FblthpSource(card.object_id, card.ref, card.logical_object_id, card.controller)
        for card in host.state.cards.values()
        if card.zone == "battlefield" and not card.phased_out and card.controller == seat
        and card.logical_object_id in grants and card.logical_object_id in allowed
    )


def can_look_at_top_of_library(host: Any, seat: str) -> bool:
    """True when ``seat`` controls an active Fblthp granting top-of-library visibility."""
    return bool(find_active_fblthp_sources(host, seat))


def _effective_card_text(host: Any, card: Any, field: str, *, require_truthy: bool) -> str:
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        if isinstance(data, dict):
            value = data.get(field)
            if value if require_truthy else value is not None:
                return str(value)
    record_fn = getattr(host, "card_record", None)
    if callable(record_fn):
        record = record_fn(card)
        if record is not None:
            value = getattr(record, field, None)
            if value if require_truthy else value is not None:
                return str(value)
    return str(getattr(card, field, "") or "")


def _card_type_line(host: Any, card: Any) -> str:
    return _effective_card_text(host, card, "type_line", require_truthy=True)


def _card_mana_cost(host: Any, card: Any) -> str:
    return _effective_card_text(host, card, "mana_cost", require_truthy=False)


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
    return "land" not in primary_types(type_line)


def fblthp_top_plot_origin(host: Any, seat: str, card: Any) -> PlotOrigin | None:
    """Return a trusted ``PlotOrigin`` for ``seat``'s top nonland library card."""
    from ..semantic_runtime.action_permissions import library_top_held

    if library_top_held(host.state, seat) or not is_top_nonland_library_card(host, seat, card):
        return None
    sources = find_active_fblthp_sources(host, seat)
    if not sources:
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
    spec = fblthp_top_plot_spec(host, seat, card)
    return None if spec is None else discounted_plot_requirements(host, seat, dict(spec.mana_cost))


def fblthp_top_plot_spec(host: Any, seat: str, card: Any) -> FixedCastLifecycleSpec | None:
    """Build a fixed Plot price only for a representable current mana cost."""
    if fblthp_top_plot_origin(host, seat, card) is None:
        return None
    price = _card_mana_cost(host, card).strip()
    if not price:
        return None
    try:
        return FixedCastLifecycleSpec(
            ability_id=FBLTHP_PLOT_ABILITY_ID, line_index=FBLTHP_PLOT_LINE_INDEX,
            oracle_line=f"Plot {price}", kind=FixedCastLifecycleKind.PLOT,
            cost_text=price, mana_cost=FrozenMap(parsed_cost(price)), schema_version=3,
        )
    except (ManaPlanError, ValueError):
        return None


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
    """Bind the paired clauses separately so each retains its printed source span."""
    from dataclasses import replace
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..compiler.static_runtime_nodes import runtime_handler_node
    from ..semantic_runtime.action_permissions import ACTION_PERMISSION_EVENT, ActionPermissionKind

    rows = (
        (FBLTHP_GRANT_PLOT_TEXT, GRANT_HANDLER_ID, ActionPermissionKind.GRANT_TOP_PLOT, FBLTHP_TEMPLATE_ID + "-grant"),
        (FBLTHP_ALLOW_PLOT_TEXT, FBLTHP_HANDLER_ID, ActionPermissionKind.ALLOW_TOP_PLOT, FBLTHP_TEMPLATE_ID),
    )
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if (len(nodes) != 4 or any(not n.exact or n.residual_ids for n in nodes[:2])
                or any(material_line_for(node.text).strip() != row[0]
                       for node, row in zip(nodes[2:], rows, strict=True))):
            updated.append(face)
            continue
        residuals = []
        for index, (_, handler, kind, template) in enumerate(rows, 2):
            node = nodes[index]
            descriptor = {"handler_id": handler, "schema_version": 1,
                          "event": ACTION_PERMISSION_EVENT, "permission": kind.value}
            nodes[index] = runtime_handler_node(
                node_id=node.node_id, line=node.text, span=node.span,
                compiled=(template, descriptor, DEPENDENCIES), kind="static_ability",
                event=ACTION_PERMISSION_EVENT, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
                dependency_reason="Library Plot requires current top-card and price permissions",
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
            )
        updated.append(replace(face, nodes=tuple(nodes), residuals=tuple(residuals)))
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
