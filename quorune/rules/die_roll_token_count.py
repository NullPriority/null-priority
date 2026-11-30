"""Bind one retained combat-damage d20 result to an ordinary token definition."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .night_shift_dice import roll_adjusted_game_die
from .token_creation_capability_shapes import (
    fixed_token_creation_node_capabilities,
    token_creation_component_mechanics,
)


CAPABILITY = "random.die.combat_d20_token_count"
MECHANIC = "combat-d20-token-count"
TEMPLATE = "combat-d20-token-count-v1"
FIELD = "combat_d20_token_count_version"
OUTCOME = "bound_combat_d20_token_count"
SOURCE_COMBAT_PLAYER_CONDITION = FrozenMap({"all": [
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "combat", "op": "truthy", "value": True},
    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
]})
_EVENT_CAPABILITIES = ("trigger.effect.fixed_event", "trigger.event.normalized_damage", "trigger.placement.apnap")


def die_token_count_effect(fixed_token):
    return {**fixed_token, "quantity": {FIELD: 1}}


def uses_die_token_count(value):
    return contains_nested_key(value, FIELD)


def _fixed_token_projection(effect):
    quantity = effect.get("quantity")
    if (not isinstance(quantity, Mapping) or set(quantity) != {FIELD}
            or type(quantity[FIELD]) is not int or quantity[FIELD] != 1 or "tapped" in effect):
        return None
    return {**effect, "quantity": 1}


def _fixed_token_requirements(effect):
    fixed = _fixed_token_projection(effect)
    if fixed is None:
        return ()
    dependencies = fixed_token_creation_node_capabilities(
        effects=(fixed,), target_schema=None,
        mechanic_ids=token_creation_component_mechanics((fixed,), ()),
    )
    if "token.creation.fixed_definition" not in dependencies:
        return ()
    keywords = fixed["characteristics"].get("keywords", ())
    return tuple(sorted({
        *dependencies,
        *(capability for keyword in keywords
          for capability in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES.get(keyword, ())),
    }))


def die_token_count_node_capabilities(effects, target_schema, mechanics, cost_schema):
    if MECHANIC not in mechanics and not uses_die_token_count(effects):
        return None
    if MECHANIC not in mechanics or len(effects) != 1 or target_schema is not None or cost_schema is not None:
        return ()
    dependencies = _fixed_token_requirements(effects[0])
    return (CAPABILITY, *dependencies) if dependencies else ()


def die_token_count_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not uses_die_token_count((
                program.effects, program.handlers, program.target_schema, program.cost_schema, program.event_condition,
            ))):
        return ()
    dependencies = die_token_count_node_capabilities(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if (not dependencies or (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION
            or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("A die token count requires its original untargeted source combat damage trigger")
    return (*dependencies, *_EVENT_CAPABILITIES)


def bind_die_token_count(host, item, effect, *, instruction_pointer):
    """Settle entropy once and pass the selected quantity to ordinary token creation."""
    context = item.context
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "triggered_ability" or context.get("currently_resolving") is not True
            or context.get("event") != "damage.dealt" or context.get("combat") is not True
            or context.get("target_kind") != "player" or type(context.get("amount")) is not int
            or context["amount"] <= 0 or context.get("source_zone") != "battlefield"
            or not item.source_object_id or context.get("source_object_id") != item.source_object_id
            or not context.get("source_logical_object_id") or item.targets
            or item.controller not in host.active_seats or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not die_token_count_runtime_dependencies(program)
            or (FrozenMap(effect),) != tuple(FrozenMap(child) for child in program.effects)):
        raise ValueError("A die token count requires its trusted resolving combat damage occurrence")
    scope = {"stack": item.ref, "controller": item.controller, "pointer": instruction_pointer}
    if OUTCOME not in context:
        roll = roll_adjusted_game_die(host, item, sides=20, instruction_pointer=instruction_pointer)
        context[OUTCOME] = {**scope, "result": roll.single_result}
    outcome = context[OUTCOME]
    if (not isinstance(outcome, Mapping) or set(outcome) != {*scope, "result"}
            or any(type(outcome[key]) is not type(value) or outcome[key] != value for key, value in scope.items())
            or type(outcome["result"]) is not int):
        raise ValueError("A die token count cannot reuse a different resolving instruction's roll")
    if outcome["result"] <= 0:
        return None
    return {**thaw_value(FrozenMap(effect)), "controller": item.controller, "quantity": outcome["result"]}
