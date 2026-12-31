"""Compile entry triggers that exile cards from opponents' hands."""

from ..rules.opposing_hand_creature_exile import DEPENDENCIES, TEMPLATE, opposing_hand_exile_effect
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"When (?P<source>.+?) enters, each opponent reveals their hand\. "
    r"For each opponent, exile a creature card they revealed this way until (?P<departure>.+?) leaves the battlefield\.",
    re.I,
)
_TAXED_NONLAND = re.compile(
    r"When (?P<source>.+?) enters, look at target opponent['’]s hand\. "
    r"You may exile a nonland card from it\. "
    r"For as long as that card remains exiled, its owner may play it\. "
    r"A spell cast this way costs \{2\} more to cast\.",
    re.I,
)


def opposing_hand_creature_exile_node(*, node_id, line, material_line, span, card_name,
                                      capability_registry, capability_profile, residuals):
    text = " ".join(material_line.split())
    linked = _CLAUSE.fullmatch(text)
    match = linked or _TAXED_NONLAND.fullmatch(text)
    if match is None:
        return None
    source = SourceReferenceSpec(card_name)
    roles = ("source", "departure") if linked else ("source",)
    if not all(match[key].casefold() == "this creature" or source.matches(match[key]) for key in roles):
        return None
    if not linked:
        from ..rules.invasion_of_gobakhan import ETB_DEPENDENCIES, ETB_MECHANIC, etb_effect, etb_target_schema
        from .hand_inspection_templates import FIXED_HAND_INSPECTION_MECHANIC

        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=ETB_DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event="permanent.enter.self",
            reason="Private hand inspection requires an optional nonland exile and a taxed owner play permission",
            template_id="target-opponent-hand-exile-owner-play-tax-v1",
            effects=(etb_effect(),), target_schema=etb_target_schema(),
            mechanics=(ETB_MECHANIC, FIXED_HAND_INSPECTION_MECHANIC, "cr-402-hand", "cr-115-targets"),
        )
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter.self",
        reason="Opposing hand exile requires an original source duration and one revealed creature per opponent",
        template_id=TEMPLATE, effects=(opposing_hand_exile_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "exile"),
    )
