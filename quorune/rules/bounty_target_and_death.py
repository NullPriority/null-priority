"""Bounty counters from committed target announcements."""
from _quorune_rules_native import native_opponent_target_bounty_text
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..event_counter_reference import EVENT_COUNTER_OBJECT
from ..replacement.immutable import FrozenMap
from .target_announcements import TARGET_ANNOUNCEMENT_EVENT,TARGET_ANNOUNCEMENT_CAPABILITY

TARGET_CAP='trigger.targeted_opponent_creature_bounty_counter'
TARGET_DEPS=(TARGET_CAP,TARGET_ANNOUNCEMENT_CAPABILITY,'trigger.effect.fixed_event','trigger.placement.apnap',
    'resolution.event_object.fixed_result','counter.producer.fixed_effect')


def target_condition():return {'all':[{'field':'controller','op':'ne','value':'$source.controller'},
    {'field':'types','op':'contains_any','value':['creature']},
    {'field':'stack_controller','op':'eq','value':'$source.controller'},
    {'field':'stack_kind','op':'in','value':['spell','spell_copy','activated_ability','activated_ability_copy','triggered_ability','triggered_ability_copy']}]}
def target_effect():return {'op':'place_counters','card':EVENT_COUNTER_OBJECT,'counter':'bounty','amount':1,'source':'$source'}
def runtime_dependencies(program):
    target=TARGET_CAP in program.capability_dependencies or FrozenMap(program.event_condition or {})==FrozenMap(target_condition())
    if not target:return ()
    if ((program.event,program.active_zone)!=(TARGET_ANNOUNCEMENT_EVENT,'battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(target_condition()) or len(program.effects)!=1
            or FrozenMap(program.effects[0])!=FrozenMap(target_effect()) or program.target_schema is not None
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('A bounty trigger requires its original sealed occurrence and fixed result')
    return TARGET_DEPS
