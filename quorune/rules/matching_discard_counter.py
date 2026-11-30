"""Bind one selected hand discard to the same mana value as a spell target."""
from collections.abc import Mapping

from ..additional_cost_vocabulary import DISCARD_ONE_COST
from ..errors import GameRuleError
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap
from .activation_costs import prepare_selected_zone_change_cost
from .effect_shape_walkers import contains_nested_key
from .stack_counter_followup import captured_stack_target_mana_value


CAPABILITY = "activation.cost.discard_matching_target_spell_mana_value"
FIELD = "target_spell_mana_value_discard"
MECHANIC = "activation-discard-matching-target-spell-mana-value"
COST_TEXT = "discard a card with mana value x"
RESULT_TEXT = "counter target spell with mana value x."
EFFECT = {"op": "counter_stack_target", "stack": "$target.0", FIELD: 1}
TARGET = {"zones": ["stack"], "categories": ["spell"], "count": 1}
DEPENDENCIES = (
    CAPABILITY, "stack.counter.effect", "target.revalidate_resolution",
    "casting.additional_cost.zone_change.fixed_discard",
)


def cost_matches(ability):
    return (ability.zones == ("battlefield",) and not ability.mana_ability
            and ability.cost_text.strip().casefold() == COST_TEXT
            and ability.effect_text.strip().casefold() == RESULT_TEXT)


def activation_dependencies(effects, target_schema, active_zone, cost_schema):
    if (active_zone != "battlefield" or not isinstance(cost_schema, Mapping)
            or len(effects) != 1 or type(effects[0].get(FIELD)) is not int
            or dict(effects[0]) != EFFECT or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != FrozenMap(TARGET)):
        return ()
    choices = cost_schema.get("choices", ())
    if len(choices) != 1 or not isinstance(choices[0], Mapping):
        return ()
    choice = choices[0]
    from ..activation_cost_choice import CostChoice

    try:
        if set(choice) != {"k", "n", "z", "q"}:
            return ()
        typed = CostChoice(kind=choice["k"], count=choice["n"], zone=choice["z"],
                           predicate=choice["q"]).fixed_zone_change_cost()
    except (TypeError, ValueError, KeyError):
        return ()
    if (typed is None or typed.operation != DISCARD_ONE_COST or typed.origin_zone != "hand" or typed.count != 1
            or str(cost_schema.get("text", "")).strip().casefold() != COST_TEXT
            or any(cost_schema.get(field) for field in ("uncompiled_costs", "complex_symbols", "life_payment",
                "energy_payment", "discard_source", "sacrifice_source", "exile_source", "tap_source", "untap_source"))
            or any(cost_schema.get("mana", {}).values())):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if not (contains_nested_key((program.effects, program.handlers), FIELD)
            or CAPABILITY in program.capability_dependencies):
        return ()
    dependencies = activation_dependencies(program.effects, program.target_schema, program.active_zone,
                                           program.cost_schema)
    from ..semantic_runtime.activated_abilities import (
        ACTIVATED_ABILITY_CATALOG_HANDLER_ID, activated_abilities_from_descriptors,
    )

    if (not dependencies or program.event != "activate" or program.event_condition is not None
            or len(program.handlers) > 1 or any(
                handler.get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID for handler in program.handlers
            )):
        raise ValueError("Matched discard and counter require their exact battlefield activation")
    if program.handlers:
        ability, = activated_abilities_from_descriptors(program.handlers)
        if (not cost_matches(ability) or ability.sorcery_speed or ability.activation_conditions
                or ability.target_schema != FrozenMap(TARGET) or len(ability.choices) != 1
                or FrozenMap(ability.choices[0].compact()) != FrozenMap(program.cost_schema["choices"][0])):
            raise ValueError("Matched discard target or price differs from its activation catalog")
    return dependencies


def is_closed_matching_counter_program(program):
    try:
        required = program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def is_matching_counter(program):
    return program is not None and bool(program_dependencies(program))


def available_pairs(host, actor, cost_choices, spell_refs):
    """Build actor-private candidates from ordinary discard and legal target records."""
    amounts = {}
    for ref in cost_choices:
        card = host._resolve_object(actor, ref, zones={"hand"}, owned_only=True)
        amounts.setdefault(public_mana_value(host._effective_card_data(card)), []).append(ref)
    pairs = {}
    for ref in spell_refs:
        value = captured_stack_target_mana_value(host, ref)
        if value in amounts:
            pairs[ref] = amounts[value]
    return pairs


def validate_pair(host, actor, ability, targets, response):
    if len(targets) != 1 or len(ability.choices) != 1:
        raise GameRuleError("The activation requires one spell target and one matching discard")
    refs = response.get("cost_cards") or response.get("cost_objects") or []
    card, = prepare_selected_zone_change_cost(
        host, actor=actor, cost=ability.choices[0].fixed_zone_change_cost(), refs=refs,
    )
    try:
        value = captured_stack_target_mana_value(host, targets[0])
        if public_mana_value(host._effective_card_data(card)) != value:
            raise GameRuleError("Discarded card and targeted spell must have the same mana value")
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return {"value": value, "card": card.ref, "incarnation": card.logical_object_id}


def bound_target(value):
    return {**TARGET, "mana_value": value}


def bind_counter(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not program_dependencies(program) or raw != EFFECT
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("targets_revalidated") is not True or len(item.targets) != 1):
        raise ValueError("Matched discard counter has no revalidated original activation")
    value = captured_stack_target_mana_value(host, item.targets[0])
    schema = item.context.get("target_schema_override")
    if (not isinstance(schema, Mapping) or type(schema.get("mana_value")) is not int
            or schema != bound_target(value)):
        raise ValueError("Matched discard counter lost its paid mana value")
    return {"op": "counter_stack_target", "stack": item.targets[0]}
