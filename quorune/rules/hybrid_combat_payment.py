"""Host adapter for the native hybrid-combat payment owner."""
from _quorune_rules_native import C10Neyith, native_hybrid_combat_child, native_hybrid_combat_payment_text

CAPABILITY = 'combat.resolution.hybrid_double_power_must_be_blocked'
OPERATION = 'double_power_require_block_this_combat'
MECHANIC = 'hybrid-combat-double-power-block-requirement'
DEPENDENCIES = (CAPABILITY, 'effect.choice.optional_hybrid_mana_payment', 'effect.choice.optional_fixed_mana_payment',
    'continuous.resolution.fixed_stat_multiplier', 'continuous.resolution.fixed_characteristics_until_end_of_turn',
    'combat.block.requirement_this_combat', 'target.revalidate_resolution', 'trigger.effect.fixed_event', 'trigger.placement.apnap')

target_schema = C10Neyith.target_schema
child = C10Neyith.child
validate_bound_child = C10Neyith.validate_bound_child
payment_effect = C10Neyith.payment
runtime_dependencies = C10Neyith.hybrid_runtime


def child_capabilities(effects, target_schema, mechanic_ids):
    return C10Neyith.child_capabilities(effects, target_schema, mechanic_ids)


def apply(host, effect, *, actor, reason):
    return C10Neyith.apply(host, effect, actor, reason)
