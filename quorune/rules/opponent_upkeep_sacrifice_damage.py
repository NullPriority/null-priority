from __future__ import annotations

"""One opposing upkeep player's optional creature sacrifice and unpaid source damage."""

from collections.abc import Mapping

from ..damage_source import DamageSourceSnapshot
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value


FIELD = "opponent_upkeep_sacrifice_damage_version"
CAPABILITY = "effect.choice.opponent_upkeep_sacrifice_or_damage"
TEMPLATE = "opponent-upkeep-fixed-sacrifice-or-damage-v1"
PAYER = "$context.player"
RULES = ("113.7a", "603.3a", "608.2h", "118.12", "120.1", "701.23a")


def upkeep_condition():
    return {"all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "player", "op": "ne", "value": "$source.controller"},
    ]}


def _cost(player):
    from ..fixed_effect_payment import FixedEffectPaymentSpec

    return FixedEffectPaymentSpec("sacrifice", predicate=ObjectQuerySpec(
        zones=("battlefield",), controller=player, types_all=("creature",),
    ))


def instruction(amount):
    if type(amount) is not int or amount < 1:
        raise ValueError("Upkeep sacrifice alternative requires positive fixed damage")
    return {
        "op": "offer_optional_mana_payment", "schema_version": 2, FIELD: 1, "player": PAYER,
        "payment": _cost(PAYER).to_dict(), "effects": [],
        "declined_effects": [{"op": "damage", "source": "$source", "target": PAYER, "amount": amount}],
    }


def uses_instruction(effect):
    return isinstance(effect, Mapping) and FIELD in effect


def payload_dependencies(effect):
    children = effect.get("declined_effects") if uses_instruction(effect) else None
    if (not isinstance(children, (tuple, list)) or len(children) != 1
            or not isinstance(children[0], Mapping)
            or type(effect.get(FIELD)) is not int or type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(instruction(children[0].get("amount")))):
        raise ValueError("Opponent upkeep sacrifice requires its closed unpaid source damage")
    from .scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY

    return (CAPABILITY, SCHEDULED_PLAYER_CAPABILITY, *_cost(PAYER).capabilities,
            "damage.amount.positive", "damage.result.player_life")


def node_dependencies(effect, target_schema, mechanics):
    from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
    from .scheduled_player_shapes import SCHEDULED_PLAYER_MECHANIC

    if target_schema is not None or not {FIXED_EFFECT_PAYMENT_MECHANIC, SCHEDULED_PLAYER_MECHANIC} <= set(mechanics):
        return ()
    try:
        return payload_dependencies(effect)
    except (TypeError, ValueError, KeyError):
        return ()


def program_dependencies(program, effect):
    required = node_dependencies(effect, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(upkeep_condition())
            or tuple(program.effects) != (effect,) or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None):
        raise ValueError("Opposing upkeep sacrifice requires its complete untargeted trigger")
    return required


def resolved_payment(effect, actor, *, continuation=False):
    if type(actor) is not str or not actor or actor.startswith("$"):
        raise ValueError("Upkeep sacrifice requires its bound opposing player")
    expected = set(instruction(1))
    if continuation:
        expected |= {"_choice_actor", "_legal_objects", "_stack_label"}
    cost = _cost(actor)
    children = effect.get("declined_effects")
    if (set(effect) != expected or effect.get("op") != "offer_optional_mana_payment"
            or type(effect.get("schema_version")) is not int or effect["schema_version"] != 2
            or type(effect.get(FIELD)) is not int or effect[FIELD] != 1
            or effect.get("player") != actor or continuation and effect["_choice_actor"] != actor
            or effect.get("effects") not in ([], ()) or FrozenMap(effect.get("payment", {})) != FrozenMap(cost.to_dict())
            or not isinstance(children, (list, tuple)) or len(children) != 1):
        raise ValueError("The upkeep sacrifice changed its bound cost or payer")
    child, = children
    if (not isinstance(child, Mapping) or set(child) != {"op", "source", "target", "amount", "source_snapshot"}
            or child.get("op") != "damage" or child.get("target") != actor
            or type(child.get("amount")) is not int or child["amount"] < 1):
        raise ValueError("The unpaid branch requires its original opposing player and fixed source damage")
    snapshot = DamageSourceSnapshot.from_dict(thaw_value(child["source_snapshot"]))
    if snapshot.zone != "battlefield" or snapshot.ref != child["source"]:
        raise ValueError("Unpaid upkeep damage needs its original battlefield source")
    return cost, (FrozenMap(child),)


def bind_upkeep_sacrifice_choice(item, effect, *, program=None, resuming_actor=None):
    if not uses_instruction(effect):
        return
    payer = item.context.get("player")
    if (item.kind != "triggered_ability" or item.context.get("event") != "step.begin"
            or item.context.get("step") != "upkeep" or type(payer) is not str or not payer
            or payer == item.controller or effect.get("player") != payer
            or resuming_actor is not None and resuming_actor != payer):
        raise ValueError("Only the original opposing upkeep player may choose the sacrifice")
    _, children = resolved_payment(effect, payer, continuation=resuming_actor is not None)
    if (program is None or CAPABILITY not in program.capability_dependencies or len(program.effects) != 1
            or not program_dependencies(program, program.effects[0])
            or children[0]["amount"] != program.effects[0]["declined_effects"][0]["amount"]):
        raise ValueError("Upkeep sacrifice lost its original trusted damage amount")
    source = children[0]["source_snapshot"]
    if (source["object_id"] != item.source_object_id
            or source["logical_object_id"] != item.context.get("source_logical_object_id")):
        raise ValueError("Upkeep damage lost its original source incarnation")
