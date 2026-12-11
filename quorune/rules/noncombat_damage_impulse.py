"""Bind optional ordinary current-turn play access to an original noncombat hit."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..impulse_access_model import IMPULSE_ACCESS_DECLARED_COUNT_VERSION
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


FIELD = "controlled_noncombat_opponent_damage_impulse_version"
CAPABILITY = "trigger.result.controlled_noncombat_damage_impulse_access"
TEMPLATE = "controlled-noncombat-damage-optional-impulse-v1"
BOUND_DAMAGE_COUNT_VERSION = 19
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "effect.choice.optional_fixed", "zone.impulse_access.fixed", "zone.impulse_access.declared_count",
    "zone.change.destination_replacement",
)


def effect(*, player="$controller", amount="$context.amount"):
    return {"op": "offer_optional_effect", "player": player, FIELD: 1, "effects": [
        {"op": "fixed_impulse_access", "schema_version": BOUND_DAMAGE_COUNT_VERSION,
         "player": player, "duration": "until_end_of_turn", "count": amount},
    ]}


def node_dependencies(effects, target_schema):
    if (target_schema is not None or len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(effect())):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    from .event_player_result_shapes import noncombat_opponent_draw_condition

    required = node_dependencies(program.effects, program.target_schema)
    if (not required or not native.noncombat_opponent_damage_draw_scope(program)
            or FrozenMap(program.event_condition or {}) != FrozenMap(noncombat_opponent_draw_condition())
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage):
        raise ValueError("Optional impulse access requires its original controlled noncombat opponent damage")
    return required


def bind_noncombat_impulse(host, item, raw, bound):
    if FIELD not in raw:
        return raw, bound
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    required = program_dependencies(program) if program is not None else ()
    if (not required or not host.semantic_program_is_current_trusted(program)
            or not set(required) <= set(program.capability_dependencies)
            or not node_dependencies((raw,), None)):
        raise ValueError("Noncombat impulse access requires its trusted original resolving ability")
    amount = native.committed_noncombat_opponent_impulse_damage_amount(item)
    if (item.controller not in host.active_seats or FrozenMap(bound) != FrozenMap(effect(player=item.controller, amount=amount))
            or type(bound.get(FIELD)) is not int or type(bound["effects"][0].get("count")) is not int):
        raise ValueError("Noncombat impulse access lost the exact hit quantity and original resolving controller")
    ready = {key: value for key, value in bound.items() if key != FIELD}
    ready["effects"] = [{**bound["effects"][0], "schema_version": IMPULSE_ACCESS_DECLARED_COUNT_VERSION}]
    return {key: value for key, value in raw.items() if key != FIELD}, ready


def noncombat_impulse_child_dependencies(child):
    if child.get("schema_version") != BOUND_DAMAGE_COUNT_VERSION:
        return ()
    if type(child.get("schema_version")) is not int or FrozenMap(child) != FrozenMap(effect()["effects"][0]):
        raise ValueError("The noncombat damage impulse child requires its exact original count slot")
    return DEPENDENCIES
