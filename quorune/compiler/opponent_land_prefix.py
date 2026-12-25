"""Compile one complete controller cast-triggered public opponent prefix."""

from ..native_rules import native
from ..rules import opponent_land_prefix as rules
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .fixed_numbers import fixed_number
from .gated_node import build_gated_triggered_node

_COMBAT_TARGET_LAND_PREFIX = re.compile(
    r"^Whenever (?P<subject>.+?) deals combat damage to a player, that player reveals cards from the top "
    r"of their library until they reveal (?P<count>one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) "
    r"land cards?, then puts those cards into their graveyard\.$",
    re.IGNORECASE,
)


def opponent_land_prefix_node(*, node_id, line, material_line, span, card_name="",
                              capability_registry, capability_profile, residuals):
    if native.matches_opponent_land_prefix_trigger(material_line):
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span,
            dependencies=rules.DEPENDENCIES, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
            event="spell.cast", event_condition=rules.condition(),
            reason="All opponent prefixes require their complete public reveal and simultaneous movement authority",
            template_id=rules.TEMPLATE, effects=(rules.effect(),),
        )
    match = _COMBAT_TARGET_LAND_PREFIX.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    subject = match["subject"].strip()
    if subject.casefold() != "this creature" and (not card_name or not SourceReferenceSpec(card_name).matches(subject)):
        return None
    land_count = fixed_number(match["count"])
    if land_count is None or land_count < 1:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span,
        dependencies=rules.TARGET_DEPENDENCIES, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        event="damage.dealt.self", event_condition=rules.target_condition(),
        reason="Combat target land prefix requires complete public reveal and simultaneous movement authority",
        template_id=rules.TARGET_TEMPLATE, effects=(rules.target_effect(land_count),),
    )
