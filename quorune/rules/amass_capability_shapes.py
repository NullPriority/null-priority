from __future__ import annotations

"""Closed CardProgram capability shape for ordinary fixed Amass."""

from typing import Any, Iterable, Mapping, Sequence

from ..amass import AmassError, FixedAmassSpec, canonical_amass_subtype
from ..native_rules import native
from ..replacement.immutable import FrozenMap


CAST_AMASS_FIELD = "cast_amass_version"
CAST_AMASS_RECEIPT = "_cast_amass_receipt"
CAST_AMASS_CAPABILITY = "keyword_action.amass.committed_cast_mana_value"
AMASS_THEN_HEXPROOF_TEMPLATE = "amass-then-controller-and-permanents-hexproof-v1"
AMASS_HEXPROOF_MECHANICS = ("amass", "cr-111-tokens", "cr-122-counters", "hexproof", "cr-611-continuous-effects")


def amass_then_hexproof_dependencies(effects, target_schema):
    from .all_player_turn_rules import CONTROLLER_TURN_HEXPROOF_CAPABILITY, controller_and_permanents_turn_hexproof_effects
    from .fixed_resolution_characteristic_shapes import FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY

    if len(effects) != 3 or tuple(map(FrozenMap, effects[1:])) != tuple(
            map(FrozenMap, controller_and_permanents_turn_hexproof_effects())):
        return ()
    if CAST_AMASS_FIELD in effects[0]:
        return ()
    amass = fixed_amass_node_capabilities(effects=effects[:1], target_schema=target_schema,
                                         mechanic_ids=AMASS_HEXPROOF_MECHANICS)
    if not amass:
        return ()
    return (*amass, CONTROLLER_TURN_HEXPROOF_CAPABILITY, FIXED_RESOLUTION_CHARACTERISTICS_CAPABILITY,
            "target.protection.hexproof_permanent")


def amass_then_hexproof_program_dependencies(program):
    if program.provenance.get("template_id") != AMASS_THEN_HEXPROOF_TEMPLATE:
        return ()
    required = amass_then_hexproof_dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.cost_schema is not None or program.event_condition is not None or program.handlers):
        raise ValueError("Amass and hexproof require the original ordered untargeted resolution")
    return required


def is_closed_amass_then_hexproof_program(program):
    try:
        required = amass_then_hexproof_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def cast_amass_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
    ]}


def _cast_amount():
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    return ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_MANA_VALUE, characteristic="mana_value", schema_version=8).to_dict()


def cast_amass_effect(subtype):
    return {"op": "amass", "subtype": subtype, "amount": _cast_amount(), CAST_AMASS_FIELD: 1}


def _cast_amass_dependencies(effect):
    from ..cast_event_amounts import CAST_MANA_VALUE_CAPABILITY
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    if not native.is_cast_amass_compiled_payload(effect):
        raise ValueError("Cast-amount Amass requires its complete versioned instruction")
    subtype = effect["subtype"]
    resolved = canonical_amass_subtype(subtype)
    if resolved is None or subtype != resolved.title() or FrozenMap(effect["amount"]) != FrozenMap(_cast_amount()):
        raise ValueError("Cast-amount Amass requires one canonical subtype and the committed cast amount")
    return (CAST_AMASS_CAPABILITY, "keyword_action.amass.fixed", CAST_MANA_VALUE_CAPABILITY,
            SCALAR_AMOUNT_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
            "trigger.placement.apnap")


def cast_amass_runtime_dependencies(program, subscriptions=None):
    from .effect_shape_walkers import contains_nested_key

    payload = (program.effects, program.handlers)
    if not (CAST_AMASS_CAPABILITY in program.capability_dependencies or contains_nested_key(payload, CAST_AMASS_FIELD)
            or contains_nested_key(payload, CAST_AMASS_RECEIPT)):
        return ()
    if (not native.closed_cast_amass_program(program, subscriptions is not None)
            or FrozenMap(program.event_condition or {}) != FrozenMap(cast_amass_condition())):
        raise ValueError("Cast-amount Amass requires the original untargeted controlled noncreature cast")
    return _cast_amass_dependencies(program.effects[0])


def bind_cast_amass_amount(host, item, effect):
    from .spell_cast_events import SpellCastEvent

    if CAST_AMASS_FIELD not in effect:
        return effect
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or CAST_AMASS_CAPABILITY not in program.capability_dependencies
            or not cast_amass_runtime_dependencies(program) or FrozenMap(effect) != FrozenMap(program.effects[0])):
        raise ValueError("Cast-amount Amass lost its original trusted triggered program")
    cast = SpellCastEvent.from_context(item.context.get("event_context"))
    receipt = native.cast_amass_receipt(cast, item)
    return {"op": "amass", "subtype": effect["subtype"], "amount": receipt["amount"], CAST_AMASS_RECEIPT: receipt}


def fixed_amass_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ownership for one exact fixed positive Amass action."""

    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        target_schema is not None
        or len(effects) != 1
        or not {
            "amass",
            "cr-111-tokens",
            "cr-122-counters",
        }.issubset(mechanics)
    ):
        return ()
    effect = effects[0]
    if CAST_AMASS_FIELD in effect:
        try:
            return _cast_amass_dependencies(effect)
        except (KeyError, TypeError, ValueError):
            return ()
    if set(effect) != {"op", "subtype", "amount"} or effect.get("op") != "amass":
        return ()
    try:
        FixedAmassSpec(
            subtype=effect.get("subtype"),
            amount=effect.get("amount"),
        )
    except AmassError:
        return ()
    return ("keyword_action.amass.fixed",)


__all__ = ["fixed_amass_node_capabilities"]
