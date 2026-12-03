"""Resolve two ordered fixed creature-token results from the one announced X."""

from collections.abc import Mapping

from ..fixed_token_production import fixed_token_effect_shape_is_closed
from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_OPERATION
from .effect_shape_walkers import nested_effects
from .token_creation_capability_shapes import _fixed_creature_effect_closure


CAPABILITY = "token.creation.announced_x_threshold_bonus"
TEMPLATE = "announced-x-creature-token-threshold-bonus-v1"
CONDITION_KIND = "announced_x_creature_token_threshold_bonus"


def token_bonus_effect(first, second, minimum, *, player="$controller", x="$x"):
    return {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 1,
        "condition": {"kind": CONDITION_KIND, "schema_version": 1}, "player": player,
        "cast_fact": x, "minimum": minimum,
        "effects": [{**first, "quantity": x}, {**second, "quantity": x}],
    }


def uses_token_bonus(effect):
    condition = effect.get("condition") if isinstance(effect, Mapping) else None
    return isinstance(condition, Mapping) and condition.get("kind") == CONDITION_KIND


def _validate(effect, *, player="$controller", resolved=False):
    data = thaw_value(effect)
    if not uses_token_bonus(data):
        raise ValueError("Token bonus requires its original announced-X condition")
    children = data.get("effects")
    x = data.get("cast_fact")
    minimum = data.get("minimum")
    if (not isinstance(children, list) or len(children) != 2
            or any(not isinstance(child, dict) for child in children)
            or type(data.get("schema_version")) is not int
            or type(data["condition"].get("schema_version")) is not int
            or type(minimum) is not int or not 1 <= minimum <= 20
            or (resolved and (type(x) is not int or x < 0)) or (not resolved and x != "$x")
            or data != token_bonus_effect(*children, minimum, player=player, x=x)
            or children[0].get("characteristics") == children[1].get("characteristics")):
        raise ValueError("Token bonus must retain both fixed definitions, their order, and the same announced X")
    capabilities = {CAPABILITY, RESOLUTION_CONDITION_CAPABILITY, DECLARED_AMOUNT_CAPABILITY}
    for child in children:
        if resolved and type(child.get("quantity")) is not int:
            raise ValueError("Token bonus must retain both integral token quantities")
        fixed = {**child, "quantity": 1, "controller": "$controller"}
        if (child.get("controller") != player
                or not fixed_token_effect_shape_is_closed(fixed)
                or "Creature" not in str(fixed["characteristics"].get("type_line", "")).partition(" — ")[0].split()):
            raise ValueError("Token bonus supports only two closed ordinary creature token definitions")
        owned = _fixed_creature_effect_closure(fixed)
        if not owned:
            raise ValueError("Token bonus cannot add an untrusted creation instruction")
        capabilities.update(owned[0])
    return tuple(sorted(capabilities))


def token_bonus_payload_dependencies(effect):
    return _validate(effect) if uses_token_bonus(effect) else ()


def token_bonus_node_capabilities(effects, target_schema, cost_schema):
    if not any(uses_token_bonus(effect) for effect in effects):
        return None
    if len(effects) != 1 or target_schema is not None or cost_schema is not None:
        return ()
    try:
        return token_bonus_payload_dependencies(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()


def token_bonus_program_dependencies(program):
    if not any(uses_token_bonus(effect) for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = token_bonus_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.handlers):
        raise ValueError("Token bonus requires its complete ordinary untargeted resolving spell")
    return required


def is_closed_token_bonus_program(program):
    try:
        required = token_bonus_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def require_resolving_token_bonus(host, item, actor, effect):
    """Bind the materialized instruction to its exact current stack program."""
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.controller != actor or item.kind not in {"spell", "spell_copy"} or item.targets
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not is_closed_token_bonus_program(program)):
        raise ValueError("Token bonus requires its original resolving spell or spell copy")
    announced = item.x_value if item.x_value is not None else 0
    if type(announced) is not int or announced < 0:
        raise ValueError("Token bonus requires an integral, nonnegative announced X")
    original = program.effects[0]
    children = ({**child, "controller": actor} for child in original["effects"])
    expected = token_bonus_effect(*children, original["minimum"], player=actor, x=announced)
    if FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Token bonus changed the resolving spell's original instructions or announced X")


def bound_token_bonus_children(effect, actor, stack_controller):
    if actor != stack_controller:
        raise ValueError("The original spell controller owns the announced-X token instructions")
    _validate(effect, player=actor, resolved=True)
    children = effect["effects"] if effect["cast_fact"] >= effect["minimum"] else effect["effects"][:1]
    return tuple(FrozenMap(child) for child in children)
