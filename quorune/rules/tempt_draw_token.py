"""Close a public opponent opt-in for one ordered draw and token pair."""

from collections.abc import Mapping

from ..fixed_token_production import FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID, FIXED_DISTRIBUTED_TOKEN_OPERATION
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


FIELD = "tempt_draw_token_version"
CAPABILITY = "choice.opponents.tempt_draw_and_token"
MECHANIC = "tempting-offer-draw-token"
ORDER = "tempt_offer_order"
ANSWERS = "tempt_offer_answers"
CREATORS = "tempt_accepted_creators"
STAGE_FIELDS = ("player", ORDER, ANSWERS)
ANNOUNCED_TOKEN_OFFER_VERSION = 2
UPKEEP_TREASURE_OFFER_VERSION = 3
UPKEEP_TREASURE_OFFER_TEMPLATE = "upkeep-opponent-treasure-offer-v3"
TREASURE_REWARD_FIELD = "reward_accepted_treasure_creators"


def offer_effect(token, *, version=1):
    return {"op": "offer_draw", FIELD: version, "beneficiary": "$controller", "token": token}


def offer_includes_draw(effect):
    return effect.get(FIELD) == 1


def draw_result(actor):
    return {"op": "draw", "player": actor, "count": 1, "private": True}


def token_result(token, actor):
    return {**token, "controller": actor}


def validate_offer(effect, *, materialized=False):
    if (not isinstance(effect, Mapping) or type(effect.get(FIELD)) is not int
            or effect[FIELD] not in (1, ANNOUNCED_TOKEN_OFFER_VERSION, UPKEEP_TREASURE_OFFER_VERSION)):
        raise ValueError("Tempting offer requires its exact version")
    fields = {"op", FIELD, "beneficiary", "token"}
    if materialized and set(STAGE_FIELDS) <= effect.keys():
        fields.update(STAGE_FIELDS)
    if set(effect) != fields or effect["op"] != "offer_draw":
        raise ValueError("Tempting offer has unsupported fields")
    beneficiary = effect["beneficiary"]
    if materialized:
        if type(beneficiary) is not str or not beneficiary or beneficiary.startswith("$"):
            raise ValueError("Tempting offer requires the actual resolving controller")
    elif beneficiary != "$controller":
        raise ValueError("Tempting offer must repeat for the resolving controller")
    token = thaw_value(effect["token"])
    if (not isinstance(token, dict) or token.get("op") != "create_token"
            or token.get("controller") != beneficiary or set(token) != {"op", "name", "controller", "quantity", "characteristics"}):
        raise ValueError("Tempting offer needs one ordinary token definition")
    quantity = token["quantity"]
    if offer_includes_draw(effect):
        if type(quantity) is not int or quantity != 1:
            raise ValueError("The draw and token offer needs one token")
        result_capability = "zone.draw.library_to_hand"
    elif effect[FIELD] == UPKEEP_TREASURE_OFFER_VERSION:
        from ..fixed_token_production import treasure_token_effect

        if type(quantity) is not int or FrozenMap(token) != FrozenMap(token_result(treasure_token_effect(1), beneficiary)):
            raise ValueError("The upkeep offer requires one canonical Treasure for each accepting opponent")
        result_capability = "trigger.effect.fixed_event"
    else:
        if (materialized and (type(quantity) is not int or quantity < 0)
                or not materialized and CastXAmountSpec.from_dict(quantity) != CastXAmountSpec()):
            raise ValueError("The token offer needs its spell's announced quantity")
        result_capability = DECLARED_AMOUNT_CAPABILITY
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities, token_creation_component_mechanics

    normalized = token_result({**token, "quantity": 1}, "$controller")
    mechanics = token_creation_component_mechanics((normalized,), {"cr-111-tokens"})
    required = fixed_token_creation_node_capabilities(
        effects=(normalized,), target_schema=None, mechanic_ids=set(mechanics),
    )
    if not required:
        raise ValueError("Tempting offer needs a capability-closed token definition")
    if effect[FIELD] == ANNOUNCED_TOKEN_OFFER_VERSION:
        characteristics = normalized["characteristics"]
        if characteristics.get("keywords") != ["Haste"]:
            raise ValueError("The announced token offer requires printed haste on each creature token")
        required = (*required, *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Haste"])
    return (CAPABILITY, result_capability, FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID, *required)


def all_effects(token, *, version=1):
    if version == UPKEEP_TREASURE_OFFER_VERSION:
        return (offer_effect(token, version=version),)
    effects = token, offer_effect(token, version=version)
    return (draw_result("$controller"), *effects) if version == 1 else effects


def offer_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    if (target_schema is not None or MECHANIC not in mechanic_ids or not 1 <= len(effects) <= 3
            or FIELD not in effects[-1]):
        return ()
    try:
        offer = effects[-1]
        required = validate_offer(offer)
        expected = all_effects(offer["token"], version=offer[FIELD])
        if FrozenMap({"effects": effects}) != FrozenMap({"effects": expected}):
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    return required


def offer_runtime_dependencies(program):
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = offer_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if required and program.effects[-1][FIELD] == UPKEEP_TREASURE_OFFER_VERSION:
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        expected_condition = {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "upkeep"},
        ]}
        if ((program.event, program.active_zone) != ("step.begin", "battlefield") or program.handlers
                or program.cost_schema is not None or program.trigger_limit is not None
                or FrozenMap(program.event_condition or {}) != FrozenMap(expected_condition)
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("The Treasure offer requires its original current-controller upkeep trigger")
        return (*required, "trigger.placement.apnap")
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Tempting offer requires the complete ordered resolving spell")
    return required


def opponent_result_token_effect(actor, token, recipients, *, reward_creators=False):
    effect = {"op": FIXED_DISTRIBUTED_TOKEN_OPERATION, "controller": actor,
              "token": token, CREATORS: tuple(recipients)}
    if reward_creators:
        effect[TREASURE_REWARD_FIELD] = 1
    return effect


def resolved_tempt_creators(effect, actor, apnap):
    fields = {"op", "controller", "token", CREATORS}
    if TREASURE_REWARD_FIELD in effect:
        from ..fixed_token_production import treasure_token_effect

        reward, token = effect[TREASURE_REWARD_FIELD], effect["token"]
        if (type(reward) is not int or reward != 1
                or FrozenMap(token) != FrozenMap(token_result(treasure_token_effect(1), actor))):
            raise ValueError("The accepted-creator receipt requires the original fixed Treasure instruction")
        fields.add(TREASURE_REWARD_FIELD)
    if set(effect) != fields:
        raise ValueError("Tempting offer token batch changed its sealed creator fields")
    recipients = effect[CREATORS]
    if (not isinstance(recipients, (list, tuple)) or not recipients or any(type(seat) is not str for seat in recipients)
            or tuple(recipients) != tuple(seat for seat in apnap if seat in recipients and seat != actor)):
        raise ValueError("Tempting offer token batch requires ordered active accepting opponents")
    return tuple(recipients)
