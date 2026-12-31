"""Lower the exact Aura-granted attack result through the attached ability owner."""
from ..native_rules import native
native_level_up_granted_attack = native.native_level_up_granted_attack
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.level_up_granted_attack import (
    DEPENDENCIES, MECHANIC, TEMPLATE, condition, effects,
    QUEST_DEPENDENCIES, QUEST_MECHANIC, QUEST_TEMPLATE, quest_condition, quest_effects,
)
from .gated_node import build_gated_triggered_node


def level_up_granted_attack_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    material = " ".join(material_line.split())
    quest = False
    if material.casefold().startswith("whenever a creature you control deals combat damage to a player"):
        from ..native_rules import native
        native_combat_quest_draw = native.native_combat_quest_draw

        quest = native_combat_quest_draw(material)
    if quest:
        event, event_condition, result = "damage.dealt", quest_condition(), quest_effects()
        template, mechanic, dependencies = QUEST_TEMPLATE, QUEST_MECHANIC, QUEST_DEPENDENCIES
        operation_mechanics = ("trigger-event-normalized-damage",)
    elif card_name == "Granted creature" and native_level_up_granted_attack(material):
        event, event_condition, result = "creature.attacks", condition(), effects()
        template, mechanic, dependencies = TEMPLATE, MECHANIC, DEPENDENCIES
        operation_mechanics = ("named-counter-doubling",)
    else:
        return None
    reason = ("The combat draw needs its original quest placement and current-or-last-known counter total"
              if quest else "The granted attack needs its original doubled counters and current-or-last-known power result")
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event=event, reason=reason, template_id=template, effects=result, event_condition=event_condition,
        mechanics=('cr-603-handling-triggered-abilities', *operation_mechanics, 'cr-122-counters', mechanic),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, mechanic),
    )
