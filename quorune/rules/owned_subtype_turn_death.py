"""Native sealed power and identity checks for a controlled subtype's death."""

from _quorune_rules_native import OwnedSubtypeTurnDeath


CAPABILITY = "trigger.event.own_turn_controlled_subtype_death_power_draw"

death_condition = OwnedSubtypeTurnDeath.death_condition
death_draw_effect = OwnedSubtypeTurnDeath.death_draw_effect
runtime_dependencies = OwnedSubtypeTurnDeath.runtime_dependencies
capture_death_power_context = OwnedSubtypeTurnDeath.capture_death_power_context
