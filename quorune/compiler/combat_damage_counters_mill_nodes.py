"""Static replacement node for Szadek, Lord of Secrets' combat-damage-to-player replacement."""

from __future__ import annotations

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.combat_damage_counters_mill import (
    COMBAT_DAMAGE_COUNTERS_MILL_DEPENDENCIES,
    combat_damage_counters_mill_descriptor,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .static_runtime_nodes import runtime_handler_node


_TEXT = re.compile(
    r"if (?P<source>.+?) would deal combat damage to a player, instead put that many \+1/\+1 counters on "
    r"(?P<target>.+?) and that player mills that many cards\.",
    re.I,
)


def combat_damage_counters_mill_node(
    *,
    source_name,
    node_id,
    line,
    material_line,
    span,
    capability_registry,
    capability_profile,
    residuals,
):
    normalized = " ".join(material_line.split())
    match = _TEXT.fullmatch(normalized)
    if match is None:
        return None
    ref = SourceReferenceSpec(source_name)
    src = match["source"]
    tgt = match["target"]
    if (
        (src.casefold() != "this creature" and not ref.matches(src))
        or (tgt.casefold() not in {"this creature", "it"} and not ref.matches(tgt))
    ):
        return None
    return runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        compiled=(
            "fixed-self-combat-damage-counters-mill-v1",
            combat_damage_counters_mill_descriptor(),
            COMBAT_DAMAGE_COUNTERS_MILL_DEPENDENCIES,
        ),
        kind="replacement_effect",
        event="damage",
        active_zone="battlefield",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason=(
            "Combat-damage-to-player conversion requires damage replacement ordering "
            "and counters/mill conversion authority."
        ),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
