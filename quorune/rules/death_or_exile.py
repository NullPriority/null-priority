"""Native individual death-or-exile observers and source-power departure."""

from ..native_rules import native
DeathOrExile = native.DeathOrExile


OTHER_CAPABILITY = "trigger.event.other_controlled_creature_death_or_exile"
SELF_CAPABILITY = "trigger.event.self_power_death_or_exile_destroy"
OTHER_TEMPLATE = "other-creature-death-or-exile-counter-life-v1"
SELF_TEMPLATE = "source-power-death-or-exile-destroy-v1"
OTHER_DEPENDENCIES = (
    OTHER_CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "counter.producer.fixed_effect", "life.change.effect",
)
SELF_DEPENDENCIES = (
    SELF_CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "target.revalidate_resolution", "permanent.destroy.effect",
)

other_condition = DeathOrExile.other_condition
self_condition = DeathOrExile.self_condition
other_effects = DeathOrExile.other_effects
self_effects = DeathOrExile.self_effects
self_target = DeathOrExile.self_target
runtime_dependencies = DeathOrExile.runtime_dependencies
node_capabilities = DeathOrExile.node_capabilities
