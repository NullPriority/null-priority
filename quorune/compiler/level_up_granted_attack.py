"""Lower the exact Aura-granted attack result through the attached ability owner."""
from _quorune_rules_native import native_level_up_granted_attack
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.level_up_granted_attack import (
    DEPENDENCIES, MECHANIC, TEMPLATE, condition, effects,
    QUEST_DEPENDENCIES, QUEST_MECHANIC, QUEST_TEMPLATE, quest_condition, quest_effects,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual


def level_up_granted_attack_node(*,node_id,line,material_line,span,card_name,capability_registry,capability_profile,residuals):
    material = " ".join(material_line.split())
    quest = False
    if material.casefold().startswith("whenever a creature you control deals combat damage to a player"):
        from _quorune_rules_native import native_combat_quest_draw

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
    gate=explicit_capabilities_gate(dependencies,capability_registry=capability_registry,capability_profile=capability_profile)
    reason = ("The combat draw needs its original quest placement and current-or-last-known counter total"
              if quest else "The granted attack needs its original doubled counters and current-or-last-known power result")
    blocked=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason=reason,
        blockers=gate.blockers),) if gate.blockers else ()
    closure=gate.closure
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event=event,event_condition=event_condition,effects=result,lowerable=True,exact=not blocked,
        template_id=template,runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,mechanic),
        mechanics=('cr-603-handling-triggered-abilities',*operation_mechanics,'cr-122-counters',mechanic),
        residual_ids=blocked,capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
