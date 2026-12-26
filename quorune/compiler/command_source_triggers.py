"""Exact source-zone conditions for printed command-card triggers."""

from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from ..rules.command_source_triggers import (
    UPKEEP_COVERAGE, UPKEEP_DEPENDENCIES, UPKEEP_TEMPLATE, command_upkeep_condition, command_upkeep_life,
)
from ..rules.source_references import SourceReferenceSpec


def command_source_upkeep_node(*, node_id, line, material_line, span, card_name,
                               capability_registry, capability_profile, residuals):
    match = re.fullmatch(
        r"At the beginning of your upkeep, if (?P<source>.+?) is in the command zone, you gain 2 life\.",
        " ".join(material_line.split()), re.I,
    )
    if not match or not card_name or not SourceReferenceSpec(card_name).matches(match["source"]):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        event="step.begin", active_zone="command", event_condition=command_upkeep_condition(),
        effects=(command_upkeep_life(),), template_id=UPKEEP_TEMPLATE,
        mechanics=("cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger", "cr-119-life"),
        runtime_coverage=UPKEEP_COVERAGE, dependencies=UPKEEP_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        reason="The upkeep gain requires its original command-zone source and intervening condition",
    )
