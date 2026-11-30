"""Read current other attackers and supply a stock token instruction."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap, thaw_value
from .attacking_token_results import ATTACKING_TOKEN_OPERATION
from .effect_shape_walkers import nested_effects


RESULT_FIELD = "other_attacker_token_result"
CAPABILITY = "token.creation.other_attackers_modal"
MECHANIC = "other-attackers-modal-token-results"
MAXIMUM_POWER = "greatest_power"
CREATURE_COUNT = "creature_count"
ATTACK_CONDITION = FrozenMap({"field": "controller", "op": "eq", "value": "$source.controller"})
_EVENT_CAPABILITIES = ("trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap")


def other_attacker_token_result(metric, token):
    return {**token, RESULT_FIELD: {"schema_version": 1, "metric": metric}}


def uses_other_attacker_token_result(effect):
    return isinstance(effect, Mapping) and RESULT_FIELD in effect


def _validated_token(effect):
    result = effect.get(RESULT_FIELD)
    if (not isinstance(result, Mapping) or set(result) != {"schema_version", "metric"}
            or type(result["schema_version"]) is not int or result["schema_version"] != 1):
        return None
    token = thaw_value(FrozenMap({key: value for key, value in effect.items() if key != RESULT_FIELD}))
    if (type(token.get("quantity")) is not int or token["quantity"] != 1
            or not isinstance(token.get("characteristics"), Mapping)):
        return None
    data = token["characteristics"]
    if data.get("power") != "1" or data.get("toughness") != "1":
        return None
    if result["metric"] == MAXIMUM_POWER:
        if token.get("op") != ATTACKING_TOKEN_OPERATION or token.get("tapped") is not True:
            return None
    elif result["metric"] != CREATURE_COUNT or token.get("op") != "create_token" or "tapped" in token:
        return None
    return token


def other_attacker_token_payload_dependencies(effect):
    if not uses_other_attacker_token_result(effect):
        return ()
    token = _validated_token(effect)
    if token is None:
        raise ValueError("Malformed current-attacker token descriptor")
    if token["op"] == ATTACKING_TOKEN_OPERATION:
        from .attacking_token_results import attacking_token_result_closure

        required, _ = attacking_token_result_closure(token)
    else:
        from .token_creation_capability_shapes import _fixed_token_effect_closure

        closure = _fixed_token_effect_closure(token)
        if closure is None:
            raise ValueError("Current-attacker token requires its fixed definition")
        required, _ = closure
    return (CAPABILITY, *required)


def _token_dependencies(effect, mechanics):
    from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    token = _validated_token(effect)
    if token is None:
        return ()
    data = token["characteristics"]
    owned = fixed_token_creation_node_capabilities(
        effects=(token,), target_schema=None, mechanic_ids=set(mechanics) - {MECHANIC},
    )
    if not owned:
        return ()
    keyword_capabilities = {
        capability for keyword in data.get("keywords", ())
        for capability in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES.get(keyword, ())
    }
    return tuple(sorted({*owned, *keyword_capabilities}))


def other_attacker_token_node_capabilities(effects, target_schema, mechanics, cost_schema):
    if not any(uses_other_attacker_token_result(effect) for effect in effects):
        return None
    if len(effects) != 1 or target_schema is not None or cost_schema is not None or MECHANIC not in mechanics:
        return ()
    owned = _token_dependencies(effects[0], mechanics)
    return (CAPABILITY, *owned) if owned else ()


def validate_other_attacker_modal_schema(schema):
    if (not isinstance(schema, Mapping) or set(schema) != {"mode_count", "min_modes", "max_modes", "modes"}
            or any(type(schema[key]) is not int or schema[key] != 1 for key in ("mode_count", "min_modes", "max_modes"))
            or not isinstance(schema.get("modes"), Mapping) or tuple(schema["modes"]) != ("mode_1", "mode_2")):
        raise ValueError("Other-attacker token modes require one choice from two closed branches")
    for key, metric in (("mode_1", MAXIMUM_POWER), ("mode_2", CREATURE_COUNT)):
        mode = schema["modes"][key]
        if not isinstance(mode, Mapping):
            raise ValueError("An other-attacker token mode must be a typed branch")
        effects = mode.get("effects", ())
        if (not isinstance(effects, (tuple, list)) or mode.get("groups")
                or not other_attacker_token_node_capabilities(effects, None, mode.get("mechanics", ()), None)
                or effects[0][RESULT_FIELD]["metric"] != metric):
            raise ValueError("Other-attacker token modes lost an original untargeted branch")


def other_attacker_modal_dependencies(program):
    schema = program.target_schema
    if (CAPABILITY not in program.capability_dependencies
            and not any(uses_other_attacker_token_result(effect)
                        for effect in nested_effects((program.effects, schema, program.handlers)))):
        return ()
    validate_other_attacker_modal_schema(schema)
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or FrozenMap(program.event_condition or {}) != ATTACK_CONDITION
            or program.effects or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or not {"one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)):
        raise ValueError("Other-attacker token modes require their original grouped declared attack")
    return (CAPABILITY, *_EVENT_CAPABILITIES)


def _other_attacking_creatures(host, source_identity):
    for object_id in host.state.combat.attackers:
        card = host.state.cards.get(object_id)
        if (card is not None and card.zone == "battlefield" and not card.phased_out
                and card.logical_object_id != source_identity
                and "creature" in host._effective_type_parts(card)[0]):
            yield card


def bind_other_attacker_token_result(host, item, effect):
    context = item.context
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "triggered_ability" or context.get("currently_resolving") is not True
            or context.get("event") != "creature.attacks" or not context.get("source_logical_object_id")
            or item.controller not in host.active_seats or program is None or not host.semantic_program_is_current_trusted(program)
            or not other_attacker_modal_dependencies(program) or len(item.modes) != 1 or item.targets
            or item.modes[0] not in program.target_schema["modes"]
            or tuple(FrozenMap(child) for child in program.target_schema["modes"][item.modes[0]]["effects"])
            != (FrozenMap(effect),)):
        raise ValueError("The selected token mode requires its trusted resolving grouped attack")
    attackers = tuple(_other_attacking_creatures(host, context["source_logical_object_id"]))
    token = {key: thaw_value(value) for key, value in effect.items() if key != RESULT_FIELD}
    if effect[RESULT_FIELD]["metric"] == CREATURE_COUNT:
        return {**token, "controller": item.controller, "quantity": len(attackers)} if attackers else None
    powers = tuple(host._numeric_stat(card.object_id, "power") for card in attackers)
    if any(type(power) is not int for power in powers):
        raise ValueError("The greatest current attacker power is unavailable")
    size = str(max((0, *powers)))
    return {**token, "player": item.controller, "characteristics": {**token["characteristics"], "power": size, "toughness": size}}
