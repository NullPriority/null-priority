"""Sample the original controller's experience for one exact step result."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from .experience_results import EXPERIENCE_AMOUNT, experience_amount, resolve_experience_amount


TOKEN_FIELD = "controller_experience_token_quantity"
COUNTER_FIELD = "controller_experience_target_counter_quantity"
TOKEN_CAPABILITY = "token.creation.controller_upkeep_experience"
COUNTER_CAPABILITY = "counter.producer.end_step_controller_experience"
TOKEN_MECHANIC = "controller-upkeep-experience-token-quantity"
COUNTER_MECHANIC = "controller-end-step-experience-target-counters"
TOKEN_TEMPLATE = "controller-upkeep-experience-creature-token-v1"
COUNTER_TEMPLATE = "controller-end-step-experience-target-counters-v1"


def experience_step_condition(step):
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": step},
    ]}


def experience_token_effect(token):
    return {**token, TOKEN_FIELD: 1}


def experience_target_counter_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}


def combat_experience_target_schema():
    return {**experience_target_counter_schema(), "controller_relation": "you", "source_exclusion": True}


def experience_target_counter_effect():
    return {"op": "place_counters", "card": "$target.0", "counter": "+1/+1",
            "amount": 1, "source": "$source", COUNTER_FIELD: 1}


def _result(effects, target_schema):
    if len(effects) != 1:
        return None
    effect = effects[0]
    if TOKEN_FIELD in effect:
        if (target_schema is not None or type(effect[TOKEN_FIELD]) is not int or effect[TOKEN_FIELD] != 1
                or type(effect.get("quantity")) is not int or effect["quantity"] != 1):
            return None
        from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

        token = {key: value for key, value in effect.items() if key != TOKEN_FIELD}
        required = fixed_token_creation_node_capabilities(
            effects=(token,), target_schema=None, mechanic_ids={"cr-111-tokens"},
        )
        if required:
            return "upkeep", TOKEN_FIELD, "quantity", (TOKEN_CAPABILITY, *required)
    if COUNTER_FIELD in effect:
        if (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
                or ("source_exclusion" in target_schema and target_schema["source_exclusion"] is not True)
                or FrozenMap(target_schema) not in (FrozenMap(experience_target_counter_schema()),
                                                   FrozenMap(combat_experience_target_schema()))
                or type(effect.get(COUNTER_FIELD)) is not int or type(effect.get("amount")) is not int
                or FrozenMap(effect) != FrozenMap(experience_target_counter_effect())):
            return None
        from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

        required = ("counter.producer.fixed_effect", "counter.producer.fixed_event_trigger", "target.revalidate_resolution",
                    *direct_target_predicate_capabilities(target_schema))
        if target_schema.get("source_exclusion") is True:
            return "beginning_combat", COUNTER_FIELD, "amount", ("quantity_expression.controller_experience", *required)
        return "end_step", COUNTER_FIELD, "amount", (COUNTER_CAPABILITY, *required)
    return None


def experience_scheduled_node_dependencies(effects, target_schema):
    shaped = _result(effects, target_schema)
    return (*shaped[3], "trigger.effect.fixed_event", "trigger.placement.apnap") if shaped else ()


def experience_scheduled_program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    declarations = {TOKEN_CAPABILITY, COUNTER_CAPABILITY}.intersection(program.capability_dependencies)
    if not declarations and not any(
        contains_nested_key((program.effects, program.handlers), field) for field in (TOKEN_FIELD, COUNTER_FIELD)
    ):
        return ()
    shaped = _result(program.effects, program.target_schema)
    if (shaped is None or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(experience_step_condition(shaped[0]))
            or not declarations <= set(shaped[3]) or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Scheduled experience requires the original controller step and exact result")
    return experience_scheduled_node_dependencies(program.effects, program.target_schema)


def bind_experience_scheduled_result(host, item, effect):
    if effect is None or (TOKEN_FIELD not in effect and COUNTER_FIELD not in effect):
        return effect
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Scheduled experience lost its trusted resolving ability")
    required = experience_scheduled_program_dependencies(program)
    if (not required or not set(required) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(program.effects[0])
            or item.kind != "triggered_ability" or item.context.get("event") != "step.begin"
            or item.context.get("currently_resolving") is not True):
        raise ValueError("Scheduled experience requires its original resolving trigger")
    step, field, amount_field, _ = _result(program.effects, program.target_schema)
    if item.context.get("step") != step or (
        field == COUNTER_FIELD and (item.context.get("targets_revalidated") is not True or len(item.targets) != 1)
    ):
        raise ValueError("Scheduled experience changed its step or announced target")
    amount = resolve_experience_amount(host, experience_amount(EXPERIENCE_AMOUNT), item)
    if not amount:
        return None
    return {**{key: value for key, value in effect.items() if key != field}, amount_field: amount}
