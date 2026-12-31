"""Lower the exact named-source attack and counted Saga counter result."""

from ..native_rules import native
native_saga_lore_reward_text = native.native_saga_lore_reward_text

from ..replacement.immutable import FrozenMap
from ..rules.saga_lore_reward import TEMPLATE, saga_lore_reward_choice, source_attack_condition
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re


def source_attack_lore_reward_matches(body, source_name):
    if not source_name:
        return False
    source = SourceReferenceSpec(source_name)
    names = tuple(name for name in (source.full_name, source.shortened_name) if name)
    return native_saga_lore_reward_text(" ".join(body.split()), names, re)


def source_attack_lore_reward_result(binding, body, source_name):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("creature.attacks", "source_attacks", "battlefield")
            or FrozenMap(binding.event_condition or {}) != FrozenMap(source_attack_condition())
            or body != binding.body or not source_attack_lore_reward_matches(body, source_name)):
        return None
    return TEMPLATE, (saga_lore_reward_choice(),), None, ("cr-122-counters",)
