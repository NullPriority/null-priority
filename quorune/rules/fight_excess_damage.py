"""Bind a resolving fight result to the original rival's committed excess."""

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from .turn_retained_resolution_mana import FIGHT_EXCESS_RED_FIELD, fight_excess_red_program_dependencies


def prepare_fight_excess_target(host, effect, actor, rival):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (type(effect.get(FIGHT_EXCESS_RED_FIELD)) is not int or effect[FIGHT_EXCESS_RED_FIELD] != 1
            or rival is None or item is None or item.controller != actor
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not fight_excess_red_program_dependencies(program)):
        raise GameRuleError("Excess mana requires the original resolving fight spell and its rival")
    return rival.logical_object_id


def settle_fight_excess_red(host, rows, target, actor):
    from ..excess_damage import excess_for_incarnation

    excess = excess_for_incarnation(rows, target)
    if excess > 0:
        host._add_mana_to_pool(actor, {"R": excess})
        from ..triggered_mana import queue_resolution_mana
        queue_resolution_mana(host, actor, {"R": excess})
