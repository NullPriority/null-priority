"""Preserve the original recurring cast draw and the scoped entry variant."""

from __future__ import annotations

from collections.abc import Mapping
from .native_rules import native
native_same_turn_draw_effect = native.native_same_turn_draw_effect
native_same_turn_draw_mode = native.native_same_turn_draw_mode
native_same_turn_draw_trigger_scope = native.native_same_turn_draw_trigger_scope

TURN_CREATURE_CAST_DRAW_FIELD = "turn_creature_cast_draw"
TURN_CREATURE_CAST_DRAW_LABEL = "Draw a card when you cast a creature spell this turn"
TURN_PERMANENT_ENTRY_DRAW_VERSION = 2
TURN_PERMANENT_ENTRY_DRAW_CAPABILITY = "trigger.delayed.same_turn_creature_enchantment_draw"


def turn_creature_cast_draw_effect(version=1):
    return native_same_turn_draw_effect(version)


def turn_draw_mode(effect, *, actor="$controller"):
    if not isinstance(effect, Mapping):
        raise ValueError("Same-turn creature-cast draw requires one closed resolving instruction")
    return native_same_turn_draw_mode(effect, actor)


def validate_turn_creature_cast_draw_effect(effect, *, actor="$controller"):
    turn_draw_mode(effect, actor=actor)


def validate_turn_creature_cast_draw_trigger(trigger):
    if not isinstance(trigger.condition, Mapping):
        raise ValueError("Same-turn creature-cast draw requires its exact repeated subscription")
    native_same_turn_draw_trigger_scope(trigger)
