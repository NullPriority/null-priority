"""Static replacement node for land-entry basic-subtype sacrifice (Kjeldoran Outpost, Heart of Yavimaya, Lake of the Dead)."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.entry_basic_land_sacrifice import (
    BASIC_LAND_SUBTYPES,
    ENTRY_LAND_SACRIFICE_DEPENDENCIES,
    entry_basic_land_sacrifice_descriptor,
)
from . import regex_working_set as re
from .static_runtime_nodes import runtime_handler_node


_TEXT = re.compile(
    r"if this land would enter, sacrifice (?:an (?P<untapped>untapped) |an? )"
    r"(?P<subtype>Plains|Island|Swamp|Mountain|Forest) instead\. "
    r"if you do, put this land onto the battlefield\. "
    r"if you don['’]t, put it into its owner['’]s graveyard\.",
    re.I,
)


def entry_basic_land_sacrifice_node(
    *,
    node_id,
    line,
    material_line,
    span,
    card_types,
    capability_registry,
    capability_profile,
    residuals,
):
    if "land" not in card_types:
        return None
    normalized = " ".join(material_line.split())
    match = _TEXT.fullmatch(normalized)
    if match is None:
        return None
    subtype = match["subtype"].casefold()
    if subtype not in BASIC_LAND_SUBTYPES:
        return None
    untapped = match["untapped"] is not None
    qualifier = "untapped-" if untapped else ""
    return runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        compiled=(
            f"intrinsic-entry-basic-land-sacrifice-{qualifier}{subtype}-v1",
            entry_basic_land_sacrifice_descriptor(subtype, requires_untapped=untapped),
            ENTRY_LAND_SACRIFICE_DEPENDENCIES,
        ),
        kind="replacement_effect",
        event="zone.change",
        active_zone="all",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            "Land-entry basic-subtype sacrifice replacement requires controlled permanent "
            "sacrifice selection and destination replacement authority."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
