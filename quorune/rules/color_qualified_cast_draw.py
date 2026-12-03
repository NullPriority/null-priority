"""Authenticate one closed public cast and draw only for its other active players."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from ..spell_history_ordinal_model import (
    COLOR_QUALIFIED_SPELL_ORDINAL_CAPABILITY, ColorQualifiedSpellOrdinalSpec,
    qualified_spell_ordinal_dependencies,
)
from .effect_shape_walkers import contains_nested_key
from .spell_history_ordinals import color_qualified_spell_cast_ordinal

COLOR_QUALIFIED_CAST_DRAW_FIELD = "color_qualified_cast_draw"
COLOR_QUALIFIED_CAST_DRAW_TEMPLATE = "color-qualified-cast-ordinal-other-player-draw-v1"
COLOR_QUALIFIED_CAST_DRAW_DEPENDENCIES = (
    COLOR_QUALIFIED_SPELL_ORDINAL_CAPABILITY, "trigger.event.normalized_spell_cast",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.draw.library_to_hand",
)


def color_qualified_cast_draw_effect(count):
    if type(count) is not int or not 1 <= count <= 10:
        raise ValueError("Color-qualified cast draw requires a bounded fixed positive count")
    return {"op": "draw_each_player", "private": True, "count": count,
            COLOR_QUALIFIED_CAST_DRAW_FIELD: 1}


def color_qualified_cast_draw_program_dependencies(program):
    if (COLOR_QUALIFIED_SPELL_ORDINAL_CAPABILITY not in program.capability_dependencies
            and COLOR_QUALIFIED_SPELL_ORDINAL_CAPABILITY not in qualified_spell_ordinal_dependencies(program.event_condition)
            and not contains_nested_key((program.effects, program.handlers, program.target_schema), COLOR_QUALIFIED_CAST_DRAW_FIELD)):
        return ()
    ColorQualifiedSpellOrdinalSpec.from_condition(program.event_condition)
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or "one_or_more_event_batch" in program.coverage or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or len(program.effects) != 1):
        raise ValueError("Color-qualified cast draw requires one original unconditioned battlefield cast result")
    effect, = program.effects
    if (type(effect.get(COLOR_QUALIFIED_CAST_DRAW_FIELD)) is not int or effect.get("private") is not True
            or FrozenMap(effect) != FrozenMap(color_qualified_cast_draw_effect(effect.get("count")))):
        raise ValueError("Color-qualified cast draw payload is outside its closed draw result")
    return COLOR_QUALIFIED_CAST_DRAW_DEPENDENCIES


def bind_color_qualified_cast_draw(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or item.kind != "triggered_ability" or context.get("event") != "spell.cast"
            or context.get("currently_resolving") is not True or item.controller not in host.active_seats):
        raise ValueError("Color-qualified cast draw lost its original resolving trigger")
    required = color_qualified_cast_draw_program_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies) or effect != program.effects[0]:
        raise ValueError("Color-qualified cast draw differs from its registered result")
    ordinal = ColorQualifiedSpellOrdinalSpec.from_condition(program.event_condition)
    if color_qualified_spell_cast_ordinal(host.state, context) != ordinal.number:
        raise ValueError("Color-qualified cast draw lost its original qualifying cast")
    caster = context["controller"]
    players = [seat for seat in host.apnap_order() if seat != caster]
    return {"op": "draw_each_player", "players": players, "count": effect["count"], "private": True} if players else None
