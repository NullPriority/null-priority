"""Host adapter for the native committed fight or block group owner."""
from _quorune_rules_native import C10Neyith, native_fight_or_block_draw_text, native_fight_or_block_group_qualifies

CAPABILITY = 'trigger.event.controlled_fight_or_block_group_draw'
EVENT = 'creature.controlled_fight_or_block_group'
MECHANIC = 'controlled-fight-or-block-group-draw'
DEPENDENCIES = (CAPABILITY, 'trigger.effect.fixed_event', 'trigger.placement.apnap', 'zone.draw.library_to_hand')

condition = C10Neyith.fight_condition
effect = C10Neyith.fight_effect
runtime_dependencies = C10Neyith.fight_runtime
participants_of = C10Neyith.participants
observed = C10Neyith.observed


def dispatch(host, *, event_id, origin, participants, trigger_batch=None, sources=None):
    return C10Neyith.dispatch(host, event_id, origin, participants, trigger_batch, sources)
