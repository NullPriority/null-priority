from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules import first_combat_outcomes as rules
from .gated_node import build_gated_triggered_node


def first_combat_outcome_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from_attack = native.matches_first_attack_combat_untap(material_line)
    if not from_attack and not native.matches_power_combat_untap(material_line):
        return None
    event, template, condition, required = (
        ("creature.attacks", rules.ATTACK_TEMPLATE, rules.attack_condition(), rules.ATTACK_DEPENDENCIES) if from_attack
        else (rules.DAMAGE_EVENT, rules.DAMAGE_TEMPLATE, rules.damage_condition(), rules.DAMAGE_DEPENDENCIES)
    )
    coverage = ((CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch", "intervening_condition")
                if from_attack else (CURRENT_ABILITY_FRAGMENT_COVERAGE,))
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=required,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=event,
        reason="The original combat and exact untap scope need their occurrence and turn-ordinal owners",
        template_id=template, event_condition=condition,
        effects=(rules.combat_effect(from_attack=from_attack),),
        runtime_coverage=coverage,
    )
