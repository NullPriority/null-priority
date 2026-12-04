"""Read the paid Treasure occurrence and reuse ordinary spell-value damage."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..cast_event_amounts import CAST_MANA_VALUE_CAPABILITY, CAST_MANA_VALUE_MECHANIC
from ..class_levels import CLASS_LIFECYCLE_CAPABILITY_ID
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC, ScalarAmountOrigin, ScalarEffectAmountSpec


CAPABILITY = "trigger.condition.cast_paid_with_treasure_mana"
FIELD = "cast_paid_with_treasure_mana"
TEMPLATE = "class-treasure-paid-cast-value-damage-v1"
MECHANICS = ("cr-120-damage", SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC)


def condition_leaf():
    return {"field": FIELD, "op": "truthy", "value": True}


def event_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        condition_leaf(),
    ]}


def damage_effect():
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_MANA_VALUE,
                                    characteristic="mana_value", schema_version=8)
    return {"op": "damage_each_opponent", "source": "$source", "amount": amount.to_dict()}


def _uses_condition(value):
    if isinstance(value, Mapping):
        return value.get("field") == FIELD or any(_uses_condition(child) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_uses_condition(child) for child in value)
    return False


def treasure_cast_dependencies(program, subscriptions=None):
    if not (CAPABILITY in program.capability_dependencies or _uses_condition(program.event_condition)):
        return ()
    if (
        (program.event, program.active_zone) != ("spell.cast", "battlefield") or subscriptions is not None
        or program.target_schema is not None or program.cost_schema is not None or program.handlers
        or program.trigger_limit is not None
        or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition())
        or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", *MECHANICS} <= set(program.coverage)
        or tuple(FrozenMap(row) for row in program.effects) != (FrozenMap(damage_effect()),)
    ):
        raise ValueError("Treasure-paid Class damage requires its exact controller cast and committed spell value")
    return CAPABILITY, CAST_MANA_VALUE_CAPABILITY, CLASS_LIFECYCLE_CAPABILITY_ID


def cast_condition_holds(leaf, context):
    from .spell_cast_events import SpellCastEvent

    if leaf != condition_leaf() or leaf["value"] is not True:
        raise ValueError("Treasure cast matching requires its closed true condition")
    return SpellCastEvent.from_context(context).treasure_mana_spent is not None


def recheck_treasure_paid_cast(program, context, controller):
    from .spell_cast_events import SpellCastEvent

    if not treasure_cast_dependencies(program) or context.get("event") != "spell.cast":
        raise ValueError("Treasure-paid damage lost its original committed cast")
    original = SpellCastEvent.from_context(context.get("event_context"))
    if (original.stack_ref != context.get("stack") or original.logical_object_id != context.get("logical_object_id")
            or original.mana_value != context.get("mana_value")):
        raise ValueError("Treasure-paid damage lost the original spell incarnation or mana value")
    return original.controller == controller and original.treasure_mana_spent is not None
