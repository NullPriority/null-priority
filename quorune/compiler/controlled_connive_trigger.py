"""Bind the distinct controlled-creature connive results to their committed event."""

from ..rules.controlled_connive_trigger import (
    DEPENDENCIES, TEMPLATE, VILLAIN_DEPENDENCIES, VILLAIN_TEMPLATE,
    condition, native_controlled_creature_connive_payment, payment_template, villain_counter_effect,
)
from .gated_node import build_gated_triggered_node


def controlled_connive_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.split())
    if native_controlled_creature_connive_payment(normalized):
        _, effects, target, mechanics = payment_template()
        dependencies, template = DEPENDENCIES, TEMPLATE
        reason = "Controlled Connive needs its committed creature fact, optional mana and fixed token"
    elif normalized.casefold() == (
        "whenever a creature you control connives, put a +1/+1 counter on that creature "
        "and a plan counter on this enchantment."
    ):
        from ..rules.controlled_connive_trigger import PLAN_DEPENDENCIES, PLAN_TEMPLATE, plan_counter_effects

        dependencies, template = PLAN_DEPENDENCIES, PLAN_TEMPLATE
        effects, target, mechanics = plan_counter_effects(), None, ("cr-122-counters",)
        reason = "Connive must retain the original creature and observing permanent independently"
    elif normalized.casefold() == (
        "whenever a creature you control connives, put a +1/+1 counter on each villain you control."
    ):
        from .counter_placement_templates import fixed_counter_placement_set_effect_template

        result = fixed_counter_placement_set_effect_template(normalized.partition(", ")[2])
        if result is None or result.target_schema is not None or result.effects != (villain_counter_effect(),):
            return None
        effects, target, mechanics = result.effects, result.target_schema, result.mechanics
        dependencies, template = VILLAIN_DEPENDENCIES, VILLAIN_TEMPLATE
        reason = "A controlled creature must finish conniving before the controlled Villain set gets counters"
    else:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event="permanent.connives", reason=reason, template_id=template,
        effects=effects, event_condition=condition(), target_schema=target,
        mechanics=("cr-603-handling-triggered-abilities", *mechanics),
    )
