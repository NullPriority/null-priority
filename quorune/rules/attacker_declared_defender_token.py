"""Bind a player-attacks-opponent trigger to a token created by the attacker attacking that opponent."""

from collections.abc import Mapping

from ..attack_batch_model import DIRECT_PLAYER_ATTACK_CAPABILITY, DIRECT_PLAYER_ATTACK_EVENT, direct_player_attack_condition
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "attacker_declared_defender_token_version"
CAPABILITY = "token.creation.attacker_declared_defender"
VARIANT = "any_player_attacks_opponent"
TEMPLATE = "attacker-declared-defender-token-v1"
MECHANIC = "attacker-declared-defender-token"


def token_effect(fixed: Mapping) -> dict:
    return {
        "op": "create_token",
        "controller": "$context.player",
        "quantity": fixed["quantity"],
        "name": fixed["name"],
        "characteristics": thaw_value(fixed["characteristics"]),
        "tapped": True,
        FIELD: 1,
    }


def closure(effect):
    from .token_creation_capability_shapes import _fixed_token_effect_closure

    expected = {"op", "controller", "quantity", "name", "characteristics", "tapped", FIELD}
    if (not isinstance(effect, Mapping)
            or set(effect) != expected
            or effect.get("op") != "create_token"
            or effect.get("controller") != "$context.player"
            or type(effect.get("quantity")) is not int or effect["quantity"] != 1
            or effect.get("tapped") is not True
            or type(effect.get(FIELD)) is not int or effect[FIELD] != 1):
        raise ValueError("Attacker-declared-defender token requires one exact fixed tapped creature token")
    thawed = thaw_value(effect)
    fixed = {
        "op": "create_token",
        "controller": "$controller",
        "name": thawed["name"],
        "quantity": thawed["quantity"],
        "characteristics": thawed["characteristics"],
        "tapped": True,
    }
    closed = _fixed_token_effect_closure(fixed)
    if (closed is None
            or "creature" not in str(thawed["characteristics"].get("type_line", "")).casefold().split(" — ")[0].split()):
        raise ValueError("Attacker-declared-defender token requires an independently closed creature definition")
    return (
        tuple(sorted({CAPABILITY, DIRECT_PLAYER_ATTACK_CAPABILITY, *closed[0]})),
        frozenset({*closed[1], MECHANIC}),
    )


def node_capabilities(effects, target_schema, mechanic_ids):
    if target_schema is not None or len(effects) != 1 or MECHANIC not in mechanic_ids:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or FIELD not in effect:
        return ()
    try:
        required, mechanics = closure(effect)
    except (TypeError, ValueError, KeyError):
        return ()
    return required if mechanics.issubset(set(mechanic_ids)) else ()


def program_dependencies(program):
    secondary = (program.target_schema, program.handlers, program.cost_schema, program.event_condition)
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, *secondary), FIELD)):
        return ()
    if (
        (program.event, program.active_zone) != (DIRECT_PLAYER_ATTACK_EVENT, "battlefield")
        or thaw_value(program.event_condition) != direct_player_attack_condition(VARIANT)
        or len(program.effects) != 1 or program.target_schema is not None or program.handlers
        or program.cost_schema is not None or program.trigger_limit is not None or program.destination is not None
        or contains_nested_key(secondary, FIELD)
        or not isinstance(program.effects[0], Mapping)
        or FIELD not in program.effects[0]
    ):
        raise ValueError("Attacker-declared-defender token requires its original player-attacks-opponent trigger")
    required, _ = closure(program.effects[0])
    return required


def bind_token(host, item, raw):
    context = item.context
    attacker, defender = context.get("player"), context.get("defender")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    copied_from = context.get("copied_from_stack")
    is_copy = item.kind == "triggered_ability_copy" or "copied_from_stack" in context
    if (
        item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or context.get("currently_resolving") is not True
        or context.get("event") != DIRECT_PLAYER_ATTACK_EVENT
        or type(attacker) is not str or attacker not in host.seats
        or type(defender) is not str or defender not in host.seats or attacker == defender
        or type(context.get("attacker_count")) is not int or context["attacker_count"] < 1
        or item.controller not in host.active_seats or item.targets
        or is_copy and (type(copied_from) is not str or not copied_from or copied_from == item.ref)
        or program is None or not host.semantic_program_is_current_trusted(program)
        or not program_dependencies(program)
        or thaw_value(raw) != thaw_value(program.effects[0])
    ):
        raise ValueError("Attacker-declared-defender token lost its original resolving attack trigger")
    if attacker not in host.active_seats:
        return None
    base = {
        "op": "create_token",
        "controller": attacker,
        "quantity": raw["quantity"],
        "name": raw["name"],
        "characteristics": thaw_value(raw["characteristics"]),
        "tapped": True,
    }
    if (defender not in host.active_seats
            or host.state.phase != "combat"
            or host.state.active_player != attacker):
        return base
    return {**base, "attacking": defender}
