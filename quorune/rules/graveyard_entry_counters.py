"""Native controlled graveyard-origin entry batch with two source counters."""

from ..native_rules import native
GraveyardEntryCounters = native.GraveyardEntryCounters


CAPABILITY = "trigger.event.controlled_graveyard_creature_entry_batch_counter"
CONDITION = "controlled_graveyard_creature_entry_first_v1"
TEMPLATE = "controlled-graveyard-creature-entry-batch-two-counters-v1"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "counter.producer.fixed_effect",
)

condition = GraveyardEntryCounters.condition
effect = GraveyardEntryCounters.effect
condition_actual = GraveyardEntryCounters.condition_actual
runtime_dependencies = GraveyardEntryCounters.runtime_dependencies
