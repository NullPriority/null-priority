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

from dataclasses import dataclass
from typing import Any

from ..cast_lifecycles import FixedCastLifecycleKind, FixedCastLifecycleSpec
from ..mana import parsed_cost
from ..replacement.immutable import FrozenMap
from .p2_common import primary_types
from .plot_cost_reduction import discounted_plot_requirements
from .rdup_1_common import GatedNodeSpec, compile_gated_faces, iter_active_battlefield_cards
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


def find_active_fblthp_sources(host: Any, seat: str) -> tuple[FblthpSource, ...]:
    """Return every live, non-phased-out battlefield Fblthp controlled by ``seat``."""
    return tuple(
        FblthpSource(
            source_object_id=card.object_id,
            source_ref=card.ref,
            source_logical_object_id=card.logical_object_id,
            controller=card.controller,
        )
        for card in iter_active_battlefield_cards(host, FBLTHP_ORACLE_ID, seat=seat)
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
    return compile_gated_faces(
        faces,
        face_name=FBLTHP_NAME,
        expected_node_count=4,
        require_clean_node_indices=(0, 1),
        dependencies=DEPENDENCIES,
        node_specs=(
            GatedNodeSpec(
                index=2,
                match_text=FBLTHP_GRANT_PLOT_TEXT,
                kind="static_ability",
                active_zone="battlefield",
                event="characteristics.evaluate",
                lowerable=True,
                template_id=f"{FBLTHP_TEMPLATE_ID}-grant",
                effects=({"op": "grant_library_top_plot_mana_cost", "schema_version": 1},),
                mechanics=("fblthp-top-plot", "cr-702-170-plot"),
                blocked_reason="Fblthp requires top-of-library plot grant equal to mana cost.",
            ),
            GatedNodeSpec(
                index=3,
                match_text=FBLTHP_ALLOW_PLOT_TEXT,
                kind="static_ability",
                active_zone="battlefield",
                event="action.permission",
                lowerable=True,
                template_id=FBLTHP_TEMPLATE_ID,
                effects=({"op": "allow_library_top_plot_nonland", "schema_version": 1},),
                mechanics=("fblthp-top-plot", "cr-702-170-plot"),
                blocked_reason="Fblthp requires plotting nonland cards from the top of the library.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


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
