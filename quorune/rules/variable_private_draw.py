"""Resolution-bound controller draws with a mandatory private discard."""

from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .optional_draw_discard import _controller_discard_dependencies

POWER = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")
FIELD = "hand_draw_link_version"
RECEIPT = "hand_draw_start"
VERSION = 23


def power_offer(discard):
    return {"op": "offer_optional_effect", "schema_version": VERSION, "player": "$controller",
            "effects": [{"op": "draw", "player": "$controller", "private": True, "count": POWER.to_dict()},
                        discard]}


def hand_sequence(discard):
    return ({"op": "draw", "player": "$controller", "private": True, FIELD: 1},
            {**discard, FIELD: 1})


def dependencies(effects):
    if len(effects) == 1:
        offer = effects[0]
        if type(offer.get("schema_version")) is not int or len(offer.get("effects", ())) != 2:
            return ()
        draw, discard = offer["effects"]
        if (FrozenMap(offer) != FrozenMap(power_offer(discard)) or draw.get("private") is not True
                or ScalarEffectAmountSpec.from_dict(draw["count"]) != POWER):
            return ()
        count = 2
        extra = ("effect.choice.optional_fixed", SCALAR_AMOUNT_CAPABILITY)
    elif len(effects) == 2:
        draw, marked = effects
        discard = {key: value for key, value in marked.items() if key != FIELD}
        if (any(type(e.get(FIELD)) is not int for e in effects) or draw.get("private") is not True
                or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, hand_sequence(discard)))):
            return ()
        count = 1
        extra = ()
    else:
        return ()
    if type(discard.get("count")) is not int or discard["count"] != count:
        return ()
    deps = _controller_discard_dependencies(discard, "$controller", requires_fixed_controller=True)
    return tuple(sorted({*deps, *extra, "zone.draw.library_to_hand"})) if deps else ()


def hand_program_dependencies(program):
    if not any(FIELD in effect for effect in program.effects):
        return ()
    if (len(program.effects) != 2 or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None):
        raise ValueError("Hand draw requires its complete untargeted resolving spell")
    required = dependencies(program.effects)
    if not required:
        raise ValueError("Expected ordered private hand draw and committed-count discard")
    return required


def bind(host, item, raw):
    from ..drawing.model import CountControllerDraw
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or program.target_schema is not None or item.targets or not dependencies(program.effects)
            or FrozenMap(raw) not in tuple(map(FrozenMap, program.effects))):
        raise ValueError("Variable draw lost its trusted ordered instructions")
    if FIELD not in raw:
        if program.event != "permanent.enter.self" or program.event_condition is not None:
            raise ValueError("Power draw requires its original self entry")
        draw, discard = raw["effects"]
        amount = resolve_scalar_effect_amount(host, draw["count"], item, use_phased_source_lki=True)
        return {**raw, "effects": [{**draw, "count": max(0, amount)}, discard]}
    seat = item.controller
    observer = CountControllerDraw(item.ref, seat)
    result = {key: value for key, value in raw.items() if key != FIELD}
    if raw["op"] == "draw":
        if RECEIPT in item.context or item.kind not in {"spell", "spell_copy"}:
            raise ValueError("Duplicate or invalid hand draw")
        item.context[RECEIPT] = {**observer.to_dict(), "count": 0}
        count = len(host.state.players[seat].zones["hand"])
        result["controller_draw_observer"] = observer.to_dict()
    else:
        count = receipt_count(item, observer)
        del item.context[RECEIPT]
    return {**result, "count": count} if count else None


def receipt_count(item, observer):
    receipt = item.context.get(RECEIPT)
    if (item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or item.ref != observer.stack_ref or item.controller != observer.controller
            or not isinstance(receipt, dict) or type(receipt.get("count")) is not int
            or receipt["count"] < 0 or receipt != {**observer.to_dict(), "count": receipt["count"]}):
        raise ValueError("Invalid instruction-scoped controller draw receipt")
    return receipt["count"]


def record_draw(state, observer, player):
    item = next((entry for entry in state.stack if entry.ref == observer.stack_ref), None)
    if item is None:
        raise ValueError("Controller draw lost its resolving spell")
    count = receipt_count(item, observer)
    if player == observer.controller:
        item.context[RECEIPT] = {**observer.to_dict(), "count": count + 1}
