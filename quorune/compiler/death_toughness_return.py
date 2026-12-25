"""Source-spanned ingress for the original controlled-creature death."""

from ..native_rules import native as _native_rules_mod
native_death_toughness_return_body = _native_rules_mod.native_death_toughness_return_body

from ..rules.death_toughness_return import (
    DEPENDENCIES, EVENT, MECHANIC, TEMPLATE, death_toughness_condition,
    death_toughness_return_effect, death_toughness_target_schema,
)
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


def death_toughness_return_node(*, node_id, line, material_line, span, card_name,
                                capability_registry, capability_profile, residuals):
    from ..native_rules import native
    from ..rules import lesser_mana_value_death_return

    material = " ".join(material_line.split())
    if native.native_source_or_flying_death_lesser_mana_value_text(material):
        result = lesser_mana_value_death_return
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=result.DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event=result.EVENT,
            reason="The target needs the original creature death and mana value.",
            template_id=result.TEMPLATE, effects=(result.effect(),),
            event_condition=result.condition(), target_schema=result.target_schema(),
            mechanics=("fixed-target-reanimation", "cr-115-targets", result.MECHANIC),
        )
    match = re.fullmatch(
        r"Whenever (?P<source>.+?) or another creature you control dies, (?P<body>.+)",
        material, re.I,
    )
    if (match is None or not SourceReferenceSpec(card_name).matches(match["source"])
            or not native_death_toughness_return_body(match["body"])):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT,
        reason="The target needs the original death's last-known toughness and incarnation.",
        template_id=TEMPLATE, effects=(death_toughness_return_effect(),),
        event_condition=death_toughness_condition(), target_schema=death_toughness_target_schema(),
        mechanics=("return-to-owner-hand", "cr-115-targets", MECHANIC),
    )
