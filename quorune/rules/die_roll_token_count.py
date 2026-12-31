"""Bind one retained combat-damage d20 result to an ordinary token definition."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..fixed_token_production import treasure_token_effect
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
ATTACK_TREASURE_CAPABILITY = "random.die.attack_d20_treasure_table"
ATTACK_TREASURE_MECHANIC = "attack-d20-treasure-table"
ATTACK_TREASURE_TEMPLATE = "attack-d20-treasure-table-v1"
ATTACK_TREASURE_VERSION = 2
SOURCE_ATTACK_CONDITION = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
SOURCE_COMBAT_PLAYER_CONDITION = FrozenMap({"all": [
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "combat", "op": "truthy", "value": True},
    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
]})
_EVENT_CAPABILITIES = ("trigger.effect.fixed_event", "trigger.event.normalized_damage", "trigger.placement.apnap")


def die_token_count_effect(fixed_token):
    return {**fixed_token, "quantity": {FIELD: 1}}


def attack_d20_treasure_effect():
    return {**treasure_token_effect(1), "quantity": {FIELD: ATTACK_TREASURE_VERSION}}


def uses_die_token_count(value):
    return contains_nested_key(value, FIELD)


def _fixed_token_projection(effect):
    quantity = effect.get("quantity")
    if (not isinstance(quantity, Mapping) or set(quantity) != {FIELD}
            or type(quantity[FIELD]) is not int or quantity[FIELD] not in (1, ATTACK_TREASURE_VERSION) or "tapped" in effect):
        return None
    if quantity[FIELD] == ATTACK_TREASURE_VERSION and FrozenMap(effect) != FrozenMap(attack_d20_treasure_effect()):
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
    if not {MECHANIC, ATTACK_TREASURE_MECHANIC}.intersection(mechanics) and not uses_die_token_count(effects):
        return None
    if len(effects) != 1 or target_schema is not None or cost_schema is not None:
        return ()
    dependencies = _fixed_token_requirements(effects[0])
    if not dependencies:
        return ()
    if effects[0]["quantity"][FIELD] == ATTACK_TREASURE_VERSION:
        return ((ATTACK_TREASURE_CAPABILITY, *dependencies)
                if ATTACK_TREASURE_MECHANIC in mechanics else ())
    return (CAPABILITY, *dependencies) if MECHANIC in mechanics else ()


def die_token_count_runtime_dependencies(program):
    if (not {CAPABILITY, ATTACK_TREASURE_CAPABILITY}.intersection(program.capability_dependencies)
            and not {MECHANIC, ATTACK_TREASURE_MECHANIC}.intersection(program.coverage)
            and not uses_die_token_count((
                program.effects, program.handlers, program.target_schema, program.cost_schema, program.event_condition,
            ))):
        return ()
    dependencies = die_token_count_node_capabilities(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if dependencies and ATTACK_TREASURE_CAPABILITY in dependencies:
        if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or FrozenMap(program.event_condition or {}) != SOURCE_ATTACK_CONDITION
                or program.handlers or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("An attack Treasure table requires its original untargeted self attack")
        return (*dependencies, "trigger.effect.fixed_event", "trigger.event.normalized_public_action",
                "trigger.placement.apnap")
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
    if (context.get("currently_resolving") is not True or not item.source_object_id
            or not context.get("source_logical_object_id") or item.targets
            or item.controller not in host.active_seats or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not die_token_count_runtime_dependencies(program)
            or (FrozenMap(effect),) != tuple(FrozenMap(child) for child in program.effects)):
        raise ValueError("A die token count requires its trusted original resolving occurrence")
    attack = effect["quantity"][FIELD] == ATTACK_TREASURE_VERSION
    if attack:
        if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or context.get("event") != "creature.attacks" or not context.get("card")):
            raise ValueError("The Treasure table requires its original attack")
    elif (item.kind != "triggered_ability" or context.get("event") != "damage.dealt" or context.get("combat") is not True
          or context.get("target_kind") != "player" or type(context.get("amount")) is not int
          or context["amount"] <= 0 or context.get("source_zone") != "battlefield"
          or context.get("source_object_id") != item.source_object_id):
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
    quantity = outcome["result"]
    if attack:
        from ..native_rules import native
        OutcomeTemplates = native.OutcomeTemplates

        quantity = OutcomeTemplates.attack_treasure_d20_quantity(quantity)
    if quantity <= 0:
        return None
    return {**thaw_value(FrozenMap(effect)), "controller": item.controller, "quantity": quantity}
