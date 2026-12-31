from __future__ import annotations

"""Compile one source-spanned count of the original spell's distinct colors."""

from ..native_rules import native
from ..rules.cast_spell_color_counters import DEPENDENCIES, MECHANIC, condition, effect
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .gated_node import build_gated_triggered_node


def cast_spell_color_counter_node(*, node_id, line, material_line, span, card_name,
                                 capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.split())
    prefix = "whenever you cast a noncreature spell, "
    suffix = " deals x damage to each opponent, where x is the number of colors that spell is."
    if normalized.casefold().startswith(prefix) and normalized.casefold().endswith(suffix):
        if capability_profile != "commander_review":
            return None
        from ..rules.cast_spell_color_counters import (
            DAMAGE_DEPENDENCIES, DAMAGE_TEMPLATE, damage_condition, damage_effect,
        )

        subject = normalized[len(prefix):-len(suffix)]
        if not (source_self_permanent_type(subject) or SourceReferenceSpec(card_name).matches(subject)):
            return None
        return build_gated_triggered_node(
            node_id=node_id, line=line, span=span, dependencies=DAMAGE_DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals, event="spell.cast", event_condition=damage_condition(),
            reason="Opponent damage needs the original noncreature spell's current or last known colors",
            template_id=DAMAGE_TEMPLATE, effects=(damage_effect(),),
            mechanics=("cr-603-handling-triggered-abilities", "cr-120-damage"),
        )
    subject = native.parse_cast_color_counter_subject(normalized)
    if subject is None or not (source_self_permanent_type(subject) or SourceReferenceSpec(card_name).matches(subject)):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="spell.cast",
        reason="Cast-color counters require the original spell incarnation and exact color retention",
        template_id="current-cast-spell-color-count-counters-v1", effects=(effect(),),
        event_condition=condition(), mechanics=("cr-122-counters", MECHANIC),
    )


def cast_spell_color_life_node(line, material_line, arguments):
    """Only the complete optional result can use the cast's live color count."""
    normalized = " ".join(material_line.casefold().replace("\u2019", "'").split())
    if normalized != ("whenever you cast a spell that's one or more colors, you may gain 1 life "
                      "for each of that spell's colors. do this only once each turn."):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.cast_spell_color_counters import life_condition, life_effect, life_limit
    from ..rules.trigger_limits import trigger_limit_capabilities

    limit = life_limit()
    return build_gated_triggered_node(
        node_id=arguments["node_id"], line=line, span=arguments["span"],
        dependencies=trigger_limit_capabilities(limit),
        capability_registry=arguments["capability_registry"],
        capability_profile=arguments["capability_profile"], residuals=arguments["residuals"],
        event="spell.cast", event_condition=life_condition(), trigger_limit=limit,
        reason="Optional life gain requires a colored spell and once-per-turn acceptance",
        template_id="fixed-optional-cast-spell-color-life-v1", effects=(life_effect(),),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "fixed-optional-effect-choice"),
        exact_uses_blockers=True,
    )
