"""Explicit opponent groups over the existing fixed attacking-token definition."""
from collections.abc import Mapping

from ..attack_batch_model import DIRECT_PLAYER_ATTACK_CAPABILITY, DIRECT_PLAYER_ATTACK_EVENT, direct_player_attack_condition
from ..attacking_opponent_model import AttackingOpponentScope, OpponentAttackDestination
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key
from .attacking_token_results import ATTACKING_TOKEN_OPERATION, attacking_token_result_closure

OPPONENT_TOKEN_SCOPE_FIELD = 'opponent_scope'
OPPONENT_ATTACKING_TOKEN_CAPABILITY = 'token.creation.fixed_per_opponent_attacking_definition'
OPPONENT_ATTACKING_TOKEN_MECHANIC = 'fixed-per-opponent-attacking-token-result'
DECLARED_DEFENDER_TOKEN_FIELD = "declared_defender_token"
DECLARED_DEFENDER_TOKEN_CAPABILITY = "token.creation.attacking_declared_defender"
DECLARED_DEFENDER_TOKEN_MECHANIC = "fixed-declared-defender-attacking-token-result"


def declared_defender_token_effect(fixed):
    scope = AttackingOpponentScope(OpponentAttackDestination.PLAYER)
    return {**fixed, "token_entry_version": 3, OPPONENT_TOKEN_SCOPE_FIELD: scope.to_dict(),
            DECLARED_DEFENDER_TOKEN_FIELD: 1}


def per_opponent_attacking_token_closure(effect):
    defender_bound = isinstance(effect, Mapping) and DECLARED_DEFENDER_TOKEN_FIELD in effect
    if defender_bound:
        scope = AttackingOpponentScope.from_dict(effect.get(OPPONENT_TOKEN_SCOPE_FIELD))
        if (type(effect[DECLARED_DEFENDER_TOKEN_FIELD]) is not int
                or effect[DECLARED_DEFENDER_TOKEN_FIELD] != 1
                or type(effect.get("quantity")) is not int or effect["quantity"] != 1
                or scope.destination is not OpponentAttackDestination.PLAYER):
            raise ValueError("Declared-defender tokens require one fixed player destination")
        effect = {key: value for key, value in effect.items() if key != DECLARED_DEFENDER_TOKEN_FIELD}
    expected = {'op', 'player', 'quantity', 'name', 'characteristics', 'tapped',
        'token_entry_version', OPPONENT_TOKEN_SCOPE_FIELD}
    if (not isinstance(effect, Mapping) or set(effect) != expected
            or effect.get('op') != ATTACKING_TOKEN_OPERATION
            or effect.get('player') != '$controller'
            or type(effect.get('token_entry_version')) is not int or effect['token_entry_version'] != 3
            or effect.get('tapped') is not True
            or type(effect.get('quantity')) is not int or effect['quantity'] < 0):
        raise ValueError('Per-opponent attacking tokens require an explicit fixed version-three result')
    AttackingOpponentScope.from_dict(effect[OPPONENT_TOKEN_SCOPE_FIELD])
    definition = {key: value for key, value in effect.items() if key != OPPONENT_TOKEN_SCOPE_FIELD}
    definition['token_entry_version'] = 1
    capabilities, mechanics = attacking_token_result_closure(definition)
    required = {*capabilities, OPPONENT_ATTACKING_TOKEN_CAPABILITY}
    required_mechanics = {*mechanics, OPPONENT_ATTACKING_TOKEN_MECHANIC}
    if defender_bound:
        required.add(DECLARED_DEFENDER_TOKEN_CAPABILITY)
        required_mechanics.add(DECLARED_DEFENDER_TOKEN_MECHANIC)
    return tuple(sorted(required)), frozenset(required_mechanics)


def declared_defender_token_program_dependencies(program):
    secondary = (program.target_schema, program.handlers, program.cost_schema, program.event_condition)
    if (DECLARED_DEFENDER_TOKEN_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, *secondary), DECLARED_DEFENDER_TOKEN_FIELD)):
        return ()
    if (
        (program.event, program.active_zone) != (DIRECT_PLAYER_ATTACK_EVENT, "battlefield")
        or thaw_value(program.event_condition) != direct_player_attack_condition("controller_attacks_player")
        or len(program.effects) != 1 or program.target_schema is not None or program.handlers
        or program.cost_schema is not None or program.trigger_limit is not None or program.destination is not None
        or contains_nested_key(secondary, DECLARED_DEFENDER_TOKEN_FIELD)
        or DECLARED_DEFENDER_TOKEN_FIELD not in program.effects[0]
    ):
        raise ValueError("Declared-defender tokens require their original untargeted player attack trigger")
    required, _ = per_opponent_attacking_token_closure(program.effects[0])
    return (DIRECT_PLAYER_ATTACK_CAPABILITY, *required)


def bind_declared_defender_token(host, item, raw):
    context = item.context
    attacker, defender = context.get("player"), context.get("defender")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    copied_from = context.get("copied_from_stack")
    is_copy = item.kind == "triggered_ability_copy" or "copied_from_stack" in context
    if (
        item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or context.get("currently_resolving") is not True or context.get("event") != DIRECT_PLAYER_ATTACK_EVENT
        or type(attacker) is not str or attacker not in host.seats
        or type(defender) is not str or defender not in host.seats or attacker == defender
        or type(context.get("attacker_count")) is not int or context["attacker_count"] < 1
        or item.controller not in host.active_seats or item.targets
        or is_copy and (type(copied_from) is not str or not copied_from or copied_from == item.ref)
        or not is_copy and attacker != item.controller
        or program is None or not host.semantic_program_is_current_trusted(program)
        or not declared_defender_token_program_dependencies(program)
        or thaw_value(raw) != thaw_value(program.effects[0])
    ):
        raise ValueError("Declared-defender tokens lost their original resolving attack trigger")
    if defender not in host.active_seats:
        return {"op": "create_token", "controller": item.controller, "quantity": raw["quantity"],
                "name": raw["name"], "characteristics": thaw_value(raw["characteristics"]), "tapped": True}
    result = {key: value for key, value in raw.items() if key != DECLARED_DEFENDER_TOKEN_FIELD}
    return {**result, "player": item.controller, "_opponents": (defender,)}


def per_opponent_token_inputs(actor, effect, *, seats, active_seats, attacking):
    """Keep one original opponent group per printed token through replacements."""
    public = {key: value for key, value in effect.items() if not key.startswith('_')}
    if public.get('player') != actor or actor not in active_seats:
        raise ValueError('Per-opponent token creation requires its active resolving controller')
    per_opponent_attacking_token_closure({**public, 'player': '$controller'})
    opponents = effect.get('_opponents', tuple(seat for seat in active_seats if seat != actor))
    if (not isinstance(opponents, (tuple, list)) or len(set(opponents)) != len(opponents)
            or any(type(seat) is not str or seat not in seats or seat == actor for seat in opponents)):
        raise ValueError('Per-opponent tokens require their original known opponent groups')
    opponents = tuple(opponents)
    groups = tuple(seat for seat in opponents for _ in range(effect['quantity']))
    return opponents, groups, {
        'name': effect['name'], 'quantity': len(groups), 'tapped': True,
        'characteristics': effect['characteristics'],
        'attacking_groups': groups if attacking else (),
    }
