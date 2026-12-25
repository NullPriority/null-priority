"""Compile the complete normalized attack-ability observation."""

from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from ..rules.attack_trigger_copy import DEPENDENCIES, EVENT, TEMPLATE, condition, effects
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_pattern


_PREFIX = "Whenever a creature you control attacking causes a triggered ability of that creature to trigger, "


def attack_trigger_copy_node(*, node_id, line, material_line, span,
                             source_name, capability_registry, capability_profile, residuals):
    if not material_line.casefold().startswith(_PREFIX.casefold()):
        return None
    self_ref = rf"(?:{SourceReferenceSpec(source_name).regex_pattern}|{source_self_permanent_pattern()})"
    if not re.fullmatch(
        rf"{_PREFIX}put a quest counter on {self_ref}\. Then if it has four or more quest counters on it, "
        r"you may copy that ability\. You may choose new targets for the copy\.",
        material_line, re.IGNORECASE,
    ):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT,
        reason="Attack-trigger copying needs its declared occurrence, quest counter and stack-copy owners.",
        template_id=TEMPLATE, effects=effects(), event_condition=condition(),
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-public-action",
                   "cr-122-counters", "cr-707-copying-objects"),
    )
