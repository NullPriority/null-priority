"""Read the paid Treasure occurrence and reuse ordinary spell-value damage."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..cast_event_amounts import CAST_MANA_VALUE_CAPABILITY, CAST_MANA_VALUE_MECHANIC
from ..class_levels import CLASS_LIFECYCLE_CAPABILITY_ID
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC, ScalarAmountOrigin, ScalarEffectAmountSpec
from ..source_entry_cast_information import TREASURE_PAID_CAST_CAPABILITY as CAPABILITY

FIELD = "cast_paid_with_treasure_mana"
TEMPLATE = "class-treasure-paid-cast-value-damage-v1"
MECHANICS = ("cr-120-damage", SCALAR_AMOUNT_MECHANIC, CAST_MANA_VALUE_MECHANIC)
DRAW_LOSS_CAPABILITY = "trigger.result.cast_paid_with_treasure_draw_loss"
DRAW_LOSS_MECHANICS = ("fixed-controller-effect-sequence", "cr-121-drawing-a-card", "cr-119-life")
DRAW_LOSS_DEPENDENCIES = (
    CAPABILITY, DRAW_LOSS_CAPABILITY, "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap", "resolution.effect_sequence.fixed_controller", "zone.draw.library_to_hand", "life.change.effect",
)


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


def treasure_cast_dependencies(program, subscriptions=None):
    is_draw_loss = DRAW_LOSS_CAPABILITY in program.capability_dependencies
    if not (is_draw_loss or CAPABILITY in program.capability_dependencies
            or native.paid_cast_mentions_field(program.event_condition, FIELD)):
        return ()
    from ..source_entry_cast_information import PAID_TREASURE_CONDITION_MECHANIC
    if (
        not is_draw_loss
        and program.event == "permanent.enter.self"
        and PAID_TREASURE_CONDITION_MECHANIC in getattr(program, "coverage", ())
        and not native.paid_cast_mentions_field(program.event_condition, FIELD)
    ):
        return ()
    mechanics = DRAW_LOSS_MECHANICS if is_draw_loss else MECHANICS
    if not native.paid_cast_common_scope(
        program, subscriptions is not None,
        FrozenMap(program.event_condition or {}) == FrozenMap(event_condition()),
        {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", *mechanics},
    ):
        raise ValueError("Treasure-paid result requires its exact controller cast and ordered result")
    if is_draw_loss:
        if not native.paid_cast_draw_loss_matches(program.effects, FrozenMap):
            raise ValueError("Treasure-paid draw requires one private draw followed by fixed controller life loss")
        return DRAW_LOSS_DEPENDENCIES
    if tuple(FrozenMap(row) for row in program.effects) != (FrozenMap(damage_effect()),):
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
    valid = native.paid_cast_validate_receipt(
        original, context, controller, DRAW_LOSS_CAPABILITY in program.capability_dependencies,
    )
    if valid is None:
        raise ValueError("Treasure-paid damage lost the original spell incarnation or mana value")
    return valid
