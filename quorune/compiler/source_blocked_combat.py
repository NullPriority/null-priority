"""Lower blocked attacker outcomes and paid turn requirements."""

from ..native_rules import native
from ..rules.source_blocked_combat import (
    BLOCKED_DAMAGE_MECHANICS, BLOCKED_DAMAGE_TEMPLATES, blocked_damage_condition,
    blocked_damage_dependencies, blocked_damage_effect, blocked_damage_target,
    BLOCKED_EXTRA_COMBAT_TEMPLATE, MUST_BLOCK_SOURCE_CAPABILITY, MUST_BLOCK_SOURCE_MECHANIC, MUST_BLOCK_SOURCE_TEMPLATE,
    blocked_extra_combat_condition, blocked_extra_combat_dependencies, blocked_extra_combat_effect,
    must_block_source_activation_capabilities, must_block_source_effect, must_block_source_price,
)
from ..rules.source_references import SourceReferenceSpec
from .activated_costs import activated_ability_cost
from .capability_gate_helpers import mechanic_activation_gate
from .gated_node import build_gated_triggered_node


def blocked_extra_combat_node(*, node_id, line, material_line, span, card_name, capability_registry,
                              capability_profile, residuals):
    normalized = " ".join(material_line.split())
    if normalized.casefold().endswith(" assigns no combat damage this turn."):
        for attached, (attacker, affected) in enumerate((
            ("this creature", "this creature"), ("enchanted creature", "the first creature"),
        )):
            if normalized.casefold() == (
                f"whenever {attacker} becomes blocked, you may have it deal damage equal to its power "
                f"to target creature. if you do, {affected} assigns no combat damage this turn."
            ):
                return build_gated_triggered_node(
                    node_id=node_id, line=line, span=span, dependencies=blocked_damage_dependencies(attached),
                    capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
                    event="creature.becomes_blocked", template_id=BLOCKED_DAMAGE_TEMPLATES[attached],
                    reason="Optional blocked power damage needs the original attacker and turn assignment rule",
                    event_condition=blocked_damage_condition(attached), effects=(blocked_damage_effect(),),
                    target_schema=blocked_damage_target(), mechanics=BLOCKED_DAMAGE_MECHANICS,
                )
    subject = native.source_blocked_extra_combat_subject(normalized)
    if subject is None or not SourceReferenceSpec(card_name).matches(subject):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=blocked_extra_combat_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='creature.becomes_blocked',
        reason='The blocked source requires a committed blocking occurrence and its controlled extra combat effect',
        template_id=BLOCKED_EXTRA_COMBAT_TEMPLATE, effects=(blocked_extra_combat_effect(),),
        event_condition=blocked_extra_combat_condition(),
        mechanics=('fixed-extra-combat-after-untap', 'trigger-event-normalized-public-action', 'cr-603-handling-triggered-abilities'),
    )


def must_block_source_activation(ability, text, *, source_name, public_timing):
    subject = native.must_be_blocked_each_combat_subject(" ".join(text.split()))
    if (subject is None or not SourceReferenceSpec(source_name).matches(subject)
            or public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None
            or not must_block_source_price(activated_ability_cost(ability))):
        return None
    return (MUST_BLOCK_SOURCE_TEMPLATE, (must_block_source_effect(),), None,
            (MUST_BLOCK_SOURCE_MECHANIC, "cr-509-declare-blockers-step", "cr-611-continuous-effects"))


def must_block_source_activation_gate(**scope):
    return mechanic_activation_gate(
        scope,
        mechanic=MUST_BLOCK_SOURCE_MECHANIC,
        capability_fn=must_block_source_activation_capabilities,
        fallback_capability=MUST_BLOCK_SOURCE_CAPABILITY,
    )
