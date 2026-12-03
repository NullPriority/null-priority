"""Closed announced-X choices and their authorized token creators."""

from collections.abc import Mapping

from ..fixed_token_production import (
    FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID, FIXED_DISTRIBUTED_TOKEN_OPERATION, FixedTokenCreatorScope,
)
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import COMMITTED_TOKEN_CREATOR_COUNTS_FIELD
from .effect_shape_walkers import nested_effects

PAIRED_TOKEN_FIELD = "paired_token_creators"
TOKEN_OFFER_FIELD = "announced_token_offer"
TOKEN_OFFER_ORDER = "token_offer_order"
TOKEN_OFFER_ANSWERS = "token_offer_answers"
_TOKEN_OFFER_FIELDS = frozenset({"op", TOKEN_OFFER_FIELD, "beneficiary", "token", "x"})
_TOKEN_OFFER_STAGE = frozenset({"player", TOKEN_OFFER_ORDER, TOKEN_OFFER_ANSWERS})
PAIRED_TOKEN_STATS = "stats"
PAIRED_TOKEN_QUANTITY = "quantity"
_FIELDS = frozenset({"op", "player", PAIRED_TOKEN_FIELD, "token", "x", "x_use"})


def uses_announced_token_offer(effect):
    return isinstance(effect, Mapping) and TOKEN_OFFER_FIELD in effect


def uses_paired_token_creators(effect):
    return isinstance(effect, Mapping) and (PAIRED_TOKEN_FIELD in effect or uses_announced_token_offer(effect))


def announced_token_offer_effects(token):
    amount = CastXAmountSpec().to_dict()
    initial = {**token, "quantity": amount}
    offer = {
        "op": "choose_option", TOKEN_OFFER_FIELD: 1, "beneficiary": "$controller", "token": token, "x": amount,
    }
    return initial, offer


def announced_token_offer_inputs(effect, *, actor="$controller"):
    from .token_creation_capability_shapes import _fixed_token_effect_closure

    allowed = {_TOKEN_OFFER_FIELDS}
    if actor != "$controller":
        allowed.add(_TOKEN_OFFER_FIELDS | _TOKEN_OFFER_STAGE)
    if (
        not uses_announced_token_offer(effect) or frozenset(effect) not in allowed
        or effect["op"] != "choose_option" or type(effect[TOKEN_OFFER_FIELD]) is not int
        or effect[TOKEN_OFFER_FIELD] != 1 or effect["beneficiary"] != actor
    ):
        raise ValueError("Token offer requires its original resolving controller and version")
    token, count = thaw_value(effect["token"]), effect["x"]
    if actor == "$controller":
        if CastXAmountSpec.from_dict(count) != CastXAmountSpec():
            raise ValueError("Token offer requires its unscaled announced X")
    elif type(count) is not int or count < 0:
        raise ValueError("Token offer requires a resolved nonnegative X")
    if (
        not isinstance(token, dict) or set(token) != {"op", "name", "controller", "quantity", "characteristics"}
        or token.get("controller") not in (actor, "$controller")
        or type(token.get("quantity")) is not int or token["quantity"] != 1
        or not isinstance(token["characteristics"], Mapping)
        or set(token["characteristics"]) - {"type_line", "colors", "power", "toughness",
                                             "literal_token_name_version", "keywords"}
        or not str(token["characteristics"].get("type_line", "")).startswith("Token Creature — ")
    ):
        raise ValueError("Token offer requires one fixed ordinary creature token definition")
    token["controller"] = "$controller"
    closure = _fixed_token_effect_closure(token)
    if closure is None:
        raise ValueError("Token offer must use the existing closed token owner")
    return token, count, closure[1]


def announced_token_offer_capabilities(effects):
    from .capabilities import capability_dependencies_for_node

    initial, offer = effects
    token, _, mechanics = announced_token_offer_inputs(offer)
    if FrozenMap(initial) != FrozenMap(announced_token_offer_effects(token)[0]):
        raise ValueError("Token offer must follow its one original token creation at the same X")
    deps = capability_dependencies_for_node(effects=(token,), target_schema=None, mechanic_ids=mechanics)
    if not deps:
        raise ValueError("The fixed token definition lacks its full rules closure")
    return tuple(sorted({*deps, FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID, DECLARED_AMOUNT_CAPABILITY}))


def announced_token_offer_results(effect, accepted, active):
    actor = effect["beneficiary"]
    token, amount, _ = announced_token_offer_inputs(effect, actor=actor)
    if amount == 0 or not accepted:
        return ()
    counts = {seat: amount for seat in accepted if seat in active}
    opponents = ({
        "op": FIXED_DISTRIBUTED_TOKEN_OPERATION, "controller": "$controller", "token": token,
        COMMITTED_TOKEN_CREATOR_COUNTS_FIELD: counts,
    },) if counts else ()
    # The opponent batch is simultaneous. The controller repeats the effect for
    # each acceptance, retaining each separate creation and replacement window.
    controller = {**token, "quantity": amount}
    return (*opponents, *(controller for _ in accepted))


def paired_token_choice_effect(token, x_use):
    return {"op": "choose_option", "player": "$controller", PAIRED_TOKEN_FIELD: 1,
            "token": token, "x": CastXAmountSpec().to_dict(), "x_use": x_use}


def paired_token_inputs(effect, *, actor="$controller"):
    from .token_creation_capability_shapes import _fixed_token_effect_closure

    if (set(effect) != _FIELDS or effect["op"] != "choose_option" or effect["player"] != actor
            or type(effect[PAIRED_TOKEN_FIELD]) is not int or effect[PAIRED_TOKEN_FIELD] != 1):
        raise ValueError("Paired token creation requires its exact controller choice")
    amount, use, token = effect["x"], effect["x_use"], thaw_value(effect["token"])
    if not isinstance(token, dict):
        raise ValueError("Paired token creation requires a token definition")
    if actor == "$controller":
        if CastXAmountSpec.from_dict(amount) != CastXAmountSpec():
            raise ValueError("Paired token creation requires the unscaled cast X")
    elif type(amount) is not int or amount < 0:
        raise ValueError("Paired token creation requires a bound nonnegative X")
    if token.get("controller") not in (actor, "$controller"):
        raise ValueError("Paired token definition changed its controller")
    token["controller"] = "$controller"
    closure = _fixed_token_effect_closure(token)
    if (closure is None or token["quantity"] != 1 or set(token["characteristics"]) != {
            "type_line", "colors", "power", "toughness", "literal_token_name_version",
        } or "tapped" in token or not token["characteristics"]["type_line"].startswith("Token Creature — ")):
        raise ValueError("Paired token creation requires one ordinary creature token definition")
    if use == PAIRED_TOKEN_STATS:
        if (token["characteristics"]["power"], token["characteristics"]["toughness"]) != ("2", "2"):
            raise ValueError("Paired token size requires the closed X/X projection")
    elif use != PAIRED_TOKEN_QUANTITY:
        raise ValueError("Paired token creation requires its cast-X result slot")
    return token, amount, use, closure


def paired_token_choice_dependencies(effect):
    _, _, _, (owned, _) = paired_token_inputs(effect)
    return (*owned, FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID, DECLARED_AMOUNT_CAPABILITY)


def paired_token_node_capabilities(effects, target_schema, cost_schema):
    if target_schema is not None or cost_schema is not None or len(effects) != 2:
        return ()
    try:
        first, second = effects
        if uses_announced_token_offer(second):
            return announced_token_offer_capabilities(effects)
        if first.get("x_use") != PAIRED_TOKEN_STATS or second.get("x_use") != PAIRED_TOKEN_QUANTITY:
            return ()
        return tuple(sorted({cap for effect in effects for cap in paired_token_choice_dependencies(effect)}))
    except (AttributeError, KeyError, TypeError, ValueError):
        return ()


def paired_token_program_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if uses_paired_token_creators(effect))
    if not marked:
        return ()
    token_offer = any(uses_announced_token_offer(effect) for effect in marked)
    expected = tuple(program.effects[1:]) if token_offer else tuple(program.effects)
    if (expected != marked or program.handlers or program.event_condition is not None
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Paired token choices require their complete untargeted spell")
    required = paired_token_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if not required:
        if token_offer:
            raise ValueError("Token offer requires the original initial creation and its ordered acceptance")
        raise ValueError("Paired token choices require both ordered cast-X instructions")
    return required


def is_closed_paired_token_program(program):
    try:
        required = paired_token_program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def paired_token_result(token, amount, use, opponent):
    if use == PAIRED_TOKEN_STATS:
        token["characteristics"].update(power=str(amount), toughness=str(amount))
    elif amount == 0:
        return ()
    else:
        token["quantity"] = amount
    return ({
        "op": FIXED_DISTRIBUTED_TOKEN_OPERATION,
        "controller": "$controller",
        "scope": FixedTokenCreatorScope.CONTROLLER_AND_CHOSEN_OPPONENT.value,
        "opponent": opponent,
        "token": token,
    },)
