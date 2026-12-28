"""Fixed creature-token definitions scaled by a revalidated original removal target."""

from collections.abc import Mapping
from ..native_rules import native
native_target_mana_value_token_definition = native.native_target_mana_value_token_definition

from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, SCALAR_AMOUNT_KIND, ScalarAmountOrigin, ScalarEffectAmountSpec
from .committed_quantity_followups import fixed_followup_capabilities
from .effect_shape_walkers import nested_effects
from .spell_closure_common import is_unconditional_direct_spell_program


TARGET_DESTRUCTION_MANA_TOKEN_CAPABILITY = "resolution.effect_program.destroy_target_mana_value_tokens"
TARGET_EXILE_MANA_TOKEN_CAPABILITY = "resolution.effect_program.exile_target_mana_value_tokens"
TARGET_DESTRUCTION_MANA_TOKEN_AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET, characteristic="mana_value")
REMOVAL_THRESHOLD_VERSION = 45


def is_removal_threshold(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "apply_if_public_condition"
            and effect.get("schema_version") == REMOVAL_THRESHOLD_VERSION)


def _threshold_result(effect, *, actor):
    if (not is_removal_threshold(effect) or type(effect["schema_version"]) is not int
            or set(effect) != {"op", "schema_version", "player", "condition", "effects", "mechanic_ids", "prefix_mechanic_ids"}
            or effect["player"] != actor or len(effect["effects"]) != 1
            or not isinstance(effect["condition"], Mapping)
            or set(effect["condition"]) != {"maximum", "amount"}
            or type(effect["condition"]["maximum"]) is not int or not 1 <= effect["condition"]["maximum"] <= 4):
        raise ValueError("A target mana-value result requires its complete removal and threshold")
    result, = effect["effects"]
    if not isinstance(result, Mapping) or result.get("op") not in {
        "draw", "scry", "surveil", "create_token", "life", "proliferate",
    }:
        raise ValueError("Unsupported removal threshold result")
    return result


def removal_threshold_dependencies(effects, schema, mechanics):
    from .fixed_effect_clause_shapes import closed_effect_component_capabilities
    from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC

    if (len(effects) != 2 or not isinstance(schema, Mapping) or schema.get("zones") != ["battlefield"]
            or type(schema.get("count")) is not int or schema["count"] != 1 or "up_to" in schema
            or effects[0].get("op") not in {"destroy", "bounce", "exile_permanent"}
            or effects[0].get("card") != "$target.0"):
        return ()
    prefix, branch = effects
    try:
        result = _threshold_result(branch, actor="$controller")
        if ScalarEffectAmountSpec.from_dict(branch["condition"]["amount"]) != TARGET_DESTRUCTION_MANA_TOKEN_AMOUNT:
            return ()
        before = set(branch["prefix_mechanic_ids"])
        after = set(branch["mechanic_ids"])
        if not (before | after | {RESOLUTION_CONDITION_MECHANIC}) <= set(mechanics):
            return ()
        move = closed_effect_component_capabilities((prefix,), target_schema=schema, mechanics=before)
        child = closed_effect_component_capabilities((result,), target_schema=None, mechanics=after)
        if not child and result["op"] == "create_token":
            child = fixed_followup_capabilities(result, allow_typed_token_ability=True)
    except (ValueError, TypeError, KeyError):
        return ()
    if not move or not child:
        return ()
    return tuple(sorted({*move, *child, "target.revalidate_resolution", RESOLUTION_CONDITION_CAPABILITY,
                         SCALAR_AMOUNT_CAPABILITY}))


def materialized_threshold_result(effect, actor):
    child = _threshold_result(effect, actor=actor)
    amount = effect["condition"]["amount"]
    if type(amount) is not int or amount < 0:
        raise ValueError("The original target's mana value was not captured")
    return (child,) if amount <= effect["condition"]["maximum"] else ()


def uses_target_destruction_mana_tokens(effect):
    if not isinstance(effect, Mapping) or effect.get("op") != "create_token":
        return False
    quantity = effect.get("quantity")
    return (isinstance(quantity, Mapping) and quantity.get("kind") == SCALAR_AMOUNT_KIND
            and quantity.get("origin") == ScalarAmountOrigin.TARGET.value and quantity.get("characteristic") == "mana_value")


def _target_destruction_scope(first, schema):
    if not isinstance(schema, Mapping) or type(schema.get("count")) is not int:
        return None
    ordinary = {"op": "destroy", "card": "$target.0"}
    baseline = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
    if (FrozenMap(schema) in (FrozenMap({**baseline, "types_any": ["artifact"]}),
                              FrozenMap({**baseline, "types_any": ["creature"], "colors_none": ["B"]}))
            and dict(first) == {**ordinary, "regeneration_prohibited": True}
            and first["regeneration_prohibited"] is True):
        return "permanent.destroy.regeneration_prohibition"
    if FrozenMap(schema) == FrozenMap({**baseline, "types_any": ["enchantment"]}) and dict(first) == ordinary:
        return "permanent.destroy.effect"
    if (FrozenMap(schema) == FrozenMap({**baseline, "types_any": ["artifact", "creature"]})
            and dict(first) == {"op": "exile_permanent", "card": "$target.0"}):
        return "permanent.exile.effect"
    return None


def target_destruction_mana_token_node_capabilities(*, effects, target_schema, cost_schema=None):
    if (cost_schema is not None or len(effects) != 2 or not isinstance(effects[0], Mapping)
            or not uses_target_destruction_mana_tokens(effects[1])):
        return ()
    first, token = effects
    destruction = _target_destruction_scope(first, target_schema)
    definition = token.get("characteristics")
    exile = destruction == "permanent.exile.effect"
    if (destruction is None or set(token) != {"op", "controller", "quantity", "name", "characteristics"}
            or token["controller"] != "$controller" or not isinstance(definition, Mapping)
            or not native_target_mana_value_token_definition(str(definition.get("type_line", "")), exile)):
        return ()
    if exile and (definition.get("power") != "1" or definition.get("toughness") != "1"
                  or definition.get("colors") not in ((), []) or "keywords" in definition
                  or "ability_fragments" in definition):
        return ()
    try:
        if ScalarEffectAmountSpec.from_dict(token["quantity"]) != TARGET_DESTRUCTION_MANA_TOKEN_AMOUNT:
            return ()
        token_caps = fixed_followup_capabilities({**token, "quantity": 1})
    except (TypeError, ValueError):
        return ()
    if not token_caps:
        return ()
    from ..compiler.bound_effect_programs import BOUND_EFFECT_PROGRAM_CAPABILITY
    from .closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_CAPABILITY

    capability = TARGET_EXILE_MANA_TOKEN_CAPABILITY if exile else TARGET_DESTRUCTION_MANA_TOKEN_CAPABILITY
    return tuple(sorted({capability, SCALAR_AMOUNT_CAPABILITY, BOUND_EFFECT_PROGRAM_CAPABILITY,
        CLOSED_EFFECT_PROGRAM_CAPABILITY, "quantity_expression.declared_effect_amount",
        *(() if exile else ("permanent.destroy.effect",)), destruction, "target.revalidate_resolution", *token_caps}))


def target_destruction_mana_token_program_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))
                   if uses_target_destruction_mana_tokens(effect))
    declared = {TARGET_DESTRUCTION_MANA_TOKEN_CAPABILITY, TARGET_EXILE_MANA_TOKEN_CAPABILITY}.intersection(
        program.capability_dependencies,
    )
    if not marked and not declared:
        return ()
    required = target_destruction_mana_token_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, cost_schema=program.cost_schema,
    )
    if (not required or declared - set(required) or marked != tuple(program.effects[1:])
            or not is_unconditional_direct_spell_program(program, check_cost_schema=False)):
        raise ValueError("Target mana-value tokens require the original complete one-target destruction or exile spell")
    return required
