"""Closed announced-X spell that adds a second token creation at ten."""

from collections.abc import Mapping

from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap
from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_OPERATION
from .effect_shape_walkers import nested_effects


TEMPLATE = "announced-x-soldier-angel-token-threshold-v1"
CAPABILITY = "token.creation.announced_x_threshold"
_KIND = "announced_x_additional_tokens"
_REQUIREMENTS = (
    CAPABILITY, RESOLUTION_CONDITION_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
    "token.creation.fixed_definition", "combat.attack.vigilance", "combat.block.flying",
)


def _token(subtype, stat, keywords, *, player, x):
    return {
        "op": "create_token", "controller": player, "name": subtype + " Token", "quantity": x,
        "characteristics": {
            "type_line": "Token Creature — " + subtype, "literal_token_name_version": 1,
            "colors": ["W"], "power": stat, "toughness": stat, "keywords": keywords,
        },
    }


def announced_x_token_threshold_effect(*, player="$controller", x="$x"):
    return {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 1,
        "player": player, "cast_fact": x,
        "condition": {"kind": _KIND, "schema_version": 1}, "minimum": 10,
        "effects": [
            _token("Soldier", "2", ["Vigilance"], player=player, x=x),
            _token("Angel", "4", ["Flying", "Vigilance"], player=player, x=x),
        ],
    }


def uses_announced_x_token_threshold(effect):
    condition = effect.get("condition") if isinstance(effect, Mapping) else None
    return isinstance(condition, Mapping) and condition.get("kind") == _KIND


def _validate(effect, *, player="$controller", resolved=False):
    x = effect.get("cast_fact")
    if (not uses_announced_x_token_threshold(effect)
            or type(effect["condition"].get("schema_version")) is not int
            or type(effect.get("schema_version")) is not int or type(effect.get("minimum")) is not int
            or type(player) is not str or not player
            or resolved and (player.startswith("$") or type(x) is not int or x < 0)
            or not resolved and x != "$x"
            or FrozenMap(effect) != FrozenMap(announced_x_token_threshold_effect(player=player, x=x))
            or resolved and any(type(child["quantity"]) is not int for child in effect["effects"])):
        raise ValueError("The announced-X token threshold must keep its complete ordered creation effects")
    return x


def announced_x_token_threshold_payload_dependencies(effect):
    if not uses_announced_x_token_threshold(effect):
        return ()
    _validate(effect)
    return _REQUIREMENTS


def announced_x_token_threshold_node_capabilities(effects, target_schema, cost_schema):
    if not any(uses_announced_x_token_threshold(effect) for effect in nested_effects(effects)):
        return None
    if len(effects) != 1 or target_schema is not None or cost_schema is not None:
        return ()
    try:
        return announced_x_token_threshold_payload_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()


def announced_x_token_threshold_program_dependencies(program):
    marked = program.provenance.get("template_id") == TEMPLATE or CAPABILITY in program.capability_dependencies
    if not marked and not any(uses_announced_x_token_threshold(effect)
                             for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = announced_x_token_threshold_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("The announced-X token threshold requires its complete untargeted spell")
    return required


def is_closed_announced_x_token_threshold(program):
    try:
        required = announced_x_token_threshold_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bound_announced_x_token_threshold_branch(effect, actor, stack_controller):
    from _quorune_rules_native import native_announced_token_threshold_branch_count

    if actor != stack_controller:
        raise ValueError("The announced-X token threshold belongs to the resolving spell's controller")
    x = _validate(effect, player=actor, resolved=True)
    count = native_announced_token_threshold_branch_count(x)
    return tuple(FrozenMap(child) for child in effect["effects"][:count])
