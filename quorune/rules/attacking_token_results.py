"""Closed fixed-definition token results entering combat through shared authority."""
from collections.abc import Mapping

ATTACKING_TOKEN_OPERATION = 'choose_fixed_attacking_token_destinations'
ATTACKING_TOKEN_CAPABILITY = 'token.creation.fixed_attacking_definition'
ATTACKING_TOKEN_MECHANIC = 'fixed-attacking-token-result'
ATTACKER_CONTROLLER_TOKEN_VERSION = 6


def _uses_attack_history(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == ATTACKING_TOKEN_OPERATION
            and isinstance(effect.get("quantity"), Mapping)
            and effect["quantity"].get("kind") == "opponents_attacked_this_turn")


def bind_attack_history_tokens(host, item, effect):
    """CR 508.3d, 508.4. Count declared opponents before choosing new recipients."""
    if not _uses_attack_history(effect):
        return effect
    from .opponents_attacked import opponents_attacked

    attacking_token_result_closure(effect)
    if item.context.get("event") != "player.attacks" or item.context.get("player") != item.controller:
        raise ValueError("Attack history tokens require their controller's declaration")
    count = opponents_attacked(host.state, item.controller)
    return {**effect, "quantity": count} if count else None


def attacking_token_result_closure(effect):
    from .token_creation_capability_shapes import _fixed_token_effect_closure
    from ..replacement.immutable import FrozenMap, thaw_value
    from .event_damage_sources import LEGENDARY_ATTACK_TOKEN_FIELD, legendary_attack_token_payload_dependencies

    if isinstance(effect, Mapping) and LEGENDARY_ATTACK_TOKEN_FIELD in effect:
        return legendary_attack_token_payload_dependencies(effect)
    version = effect.get('token_entry_version') if isinstance(effect, Mapping) else None
    from .source_counter_attacking_tokens import (
        experience_attacking_token_closure, source_counter_attacking_token_closure,
        uses_experience_attacking_tokens, uses_source_counter_attacking_tokens,
    )

    from .graveyard_mobilize import closure as graveyard_mobilize_closure, uses_graveyard_mobilize

    if _uses_attack_history(effect):
        from .opponents_attacked import CAPABILITY, OpponentsAttacked

        OpponentsAttacked.from_dict(effect["quantity"])
        if type(version) is not int or version != 1 or effect.get("tapped") is not True:
            raise ValueError("Attack history requires a tapped permanent attacking token")
        required, mechanics = attacking_token_result_closure({**effect, "quantity": 1})
        return (*required, CAPABILITY), mechanics
    if uses_graveyard_mobilize(effect):
        return graveyard_mobilize_closure(effect)
    from .graveyard_attack_tokens import uses_count, closure
    if uses_count(effect):
        return closure(effect)
    if uses_experience_attacking_tokens(effect):
        return experience_attacking_token_closure(effect)
    if uses_source_counter_attacking_tokens(effect):
        return source_counter_attacking_token_closure(effect)
    from .attacking_entry_copy import (
        DEPENDENCIES, TEMPORARY_COPY_DEPENDENCIES, TEMPORARY_COPY_VERSION, uses_copy, validate_compiled,
    )
    if isinstance(effect, Mapping) and uses_copy(effect):
        validate_compiled(effect)
        if version == TEMPORARY_COPY_VERSION:
            return TEMPORARY_COPY_DEPENDENCIES, {"cr-111-tokens", "cr-115-targets", "cr-707-copying-objects"}
        return DEPENDENCIES, {"cr-111-tokens", "cr-115-targets"}
    if type(version) is int and version == 3:
        from .per_opponent_attacking_tokens import per_opponent_attacking_token_closure
        return per_opponent_attacking_token_closure(effect)
    if type(version) is int and version == ATTACKER_CONTROLLER_TOKEN_VERSION:
        if effect.get("player") != "$context.controller" or effect.get("quantity") != 1 or effect.get("tapped") is not True:
            raise ValueError("The declared attacker controls its single tapped token")
        return attacking_token_result_closure({**effect, "player": "$controller", "token_entry_version": 1})
    expected = {'op', 'player', 'quantity', 'name', 'characteristics', 'tapped', 'token_entry_version'} | ({'token_cleanup'} if version == 2 else set())
    if (not isinstance(effect, Mapping) or set(effect) != expected
            or effect.get('op') != ATTACKING_TOKEN_OPERATION
            or effect.get('player') != '$controller'
            or type(version) is not int or version not in {1, 2}
            or type(effect.get('tapped')) is not bool):
        raise ValueError('Fixed attacking token result is malformed')
    effect = thaw_value(FrozenMap(effect))
    fixed = {'op': 'create_token', 'controller': '$controller', 'name': effect['name'],
        'quantity': effect['quantity'], 'characteristics': effect['characteristics'],
        **({'tapped': True} if effect['tapped'] else {})}
    closed = _fixed_token_effect_closure(fixed)
    if closed is None or 'creature' not in str(effect['characteristics'].get('type_line', '')).casefold().split(' — ')[0].split():
        raise ValueError('Attacking token requires an independently closed creature definition')
    from ..created_token_cleanup_model import CreatedTokenCleanupSpec, TOKEN_CLEANUP_CAPABILITY
    if version == 2: CreatedTokenCleanupSpec.from_dict(effect['token_cleanup'])
    return tuple(sorted({ATTACKING_TOKEN_CAPABILITY, *closed[0], *({TOKEN_CLEANUP_CAPABILITY} if version == 2 else set())})), closed[1]


def attacking_token_payload_dependencies(value):
    if isinstance(value, Mapping) and value.get('op') == ATTACKING_TOKEN_OPERATION:
        return attacking_token_result_closure(value)[0]
    return ()


def attacking_token_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .attacking_entry_copy import (
        TEMPORARY_COPY_VERSION, target_schema as attacking_copy_target_schema, temporary_copy_target, uses_copy,
    )
    from ..replacement.immutable import thaw_value

    if len(effects) != 1 or ATTACKING_TOKEN_MECHANIC not in mechanic_ids:
        return ()
    if uses_copy(effects[0]):
        expected = (temporary_copy_target() if effects[0].get("token_entry_version") == TEMPORARY_COPY_VERSION
                    else attacking_copy_target_schema())
        if thaw_value(target_schema) != expected:
            return ()
    elif target_schema is not None:
        return ()
    try:
        required, mechanics = attacking_token_result_closure(effects[0])
        return required if mechanics.issubset(set(mechanic_ids)) else ()
    except (TypeError, ValueError, KeyError):
        return ()
