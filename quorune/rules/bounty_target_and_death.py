"""Host adapter for the native committed-target bounty owner."""
from _quorune_rules_native import C10Bounty, native_opponent_target_bounty_text
from .target_announcements import TARGET_ANNOUNCEMENT_EVENT, TARGET_ANNOUNCEMENT_CAPABILITY

TARGET_CAP = 'trigger.targeted_opponent_creature_bounty_counter'
TARGET_DEPS = (TARGET_CAP, TARGET_ANNOUNCEMENT_CAPABILITY, 'trigger.effect.fixed_event',
               'trigger.placement.apnap', 'resolution.event_object.fixed_result',
               'counter.producer.fixed_effect')


def target_condition():
    return C10Bounty.condition()


def target_effect():
    return C10Bounty.effect()


def runtime_dependencies(program):
    return C10Bounty.runtime(program)
