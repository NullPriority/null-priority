"""Compile one source-bound reveal and an opposing-hand choice."""

from ..rules.opposing_hand_creature_exile import DEPENDENCIES, TEMPLATE, opposing_hand_exile_effect
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"When (?P<source>.+?) enters, each opponent reveals their hand\. "
    r"For each opponent, exile a creature card they revealed this way until (?P<departure>.+?) leaves the battlefield\.",
    re.I,
)


def opposing_hand_creature_exile_node(*, node_id, line, material_line, span, card_name,
                                      capability_registry, capability_profile, residuals):
    match = _CLAUSE.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    source = SourceReferenceSpec(card_name)
    if not all(match[key].casefold() == "this creature" or source.matches(match[key]) for key in ("source", "departure")):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter.self",
        reason="Opposing hand exile requires an original source duration and one revealed creature per opponent",
        template_id=TEMPLATE, effects=(opposing_hand_exile_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "exile"),
    )
