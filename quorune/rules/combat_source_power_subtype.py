"""Native source-power counters and subtype addition for one optional combat target."""

from ..native_rules import native
CombatSourcePowerSubtype = native.CombatSourcePowerSubtype


CAPABILITY = "counter.producer.source_power_optional_target_subtype"
MECHANIC = "source-power-optional-combat-target-subtype"
FIELD = "source_power_optional_subtype_version"
TEMPLATE = "combat-source-power-optional-target-mutant-v1"
DEPENDENCIES = (
    CAPABILITY, "quantity_expression.scalar_effect_amount", "quantity_expression.declared_effect_amount",
    "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
    "continuous.resolution.locked_creature_subtype_addition", "target.revalidate_resolution",
    "trigger.placement.apnap",
)

target_schema = CombatSourcePowerSubtype.target_schema
effects = CombatSourcePowerSubtype.effects
node_capabilities = CombatSourcePowerSubtype.node_capabilities
runtime_dependencies = CombatSourcePowerSubtype.runtime_dependencies
bind_effect = CombatSourcePowerSubtype.bind_effect
