"""A fixed indefinite creature form chosen by an original loyalty activation."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, FixedResolutionCharacteristicsSpec, INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION,
)
from .effect_shape_walkers import nested_effects


CAPABILITY = "activation.loyalty.indefinite_creature_overwrite"
MECHANIC = "loyalty-indefinite-creature-overwrite"
MECHANICS = (MECHANIC, "cr-115-targets", "cr-611-continuous-effects")
DEPENDENCIES = (CAPABILITY, "target.revalidate_resolution", "target.permanent.characteristic_predicate")
TARGET = FrozenMap({"zones": ["battlefield"], "categories": ["permanent"],
                    "types_any": ["artifact", "creature"], "count": 1})


def fixed_creature_overwrite_settings():
    return FixedResolutionCharacteristicsSpec(
        card_types=("Creature",), creature_subtypes=("Elk",), colors=("G",),
        remove_all_abilities=True, base_power=3, base_toughness=3,
    )


def fixed_creature_overwrite_effect():
    return {"op": CHARACTERISTIC_OPERATION, "schema_version": INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION,
            "card": "$target.0", "characteristics": fixed_creature_overwrite_settings().to_dict()}


def decode_fixed_creature_overwrite(value, *, resolved=False):
    if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int:
        raise ValueError("An indefinite creature form requires its exact typed instruction")
    card = value.get("card")
    if type(card) is not str or not card or (card.startswith("$") if resolved else card != "$target.0"):
        raise ValueError("An indefinite creature form requires its original target")
    expected = {**fixed_creature_overwrite_effect(), "card": card}
    settings = FixedResolutionCharacteristicsSpec.from_dict(value.get("characteristics"))
    if FrozenMap(value) != FrozenMap(expected) or settings != fixed_creature_overwrite_settings():
        raise ValueError("An indefinite creature form requires its exact type, color, loss and base-setting layers")
    return settings, card


def uses_loyalty_creature_overwrite(effect):
    return (effect.get("op") == CHARACTERISTIC_OPERATION
            and effect.get("schema_version") == INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION)


def loyalty_creature_overwrite_capabilities(effects, target_schema, active_zone, cost_schema):
    cost = (cost_schema or {}).get("loyalty_delta")
    if (active_zone != "battlefield" or type(cost) is not int or cost != 1 or cost_schema.get("text") != "+1"
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != TARGET or len(effects) != 1):
        return ()
    try:
        decode_fixed_creature_overwrite(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def loyalty_creature_overwrite_runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(
        uses_loyalty_creature_overwrite(effect) for effect in nested_effects(program.effects)
    ):
        return ()
    required = loyalty_creature_overwrite_capabilities(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if not required or program.event != "activate" or len(program.handlers) != 1 or program.event_condition is not None:
        raise ValueError("An indefinite creature form needs its original loyalty activation")
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != 1:
        raise ValueError("An indefinite creature form must use its original paid loyalty activation")
    return required
