"""Validate the two source-bound EOT instructions before admission."""

from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION, FixedResolutionCharacteristicsSpec
from .resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities
from .temporary_ability_grant import TEMPORARY_QUOTED_GRANT_CAPABILITY, decode_temporary_ability_grant


def animation_effect():
    form = FixedResolutionCharacteristicsSpec(
        card_types=("Creature",), creature_subtypes=("Elemental",), colors=("R", "G"),
        retain_types=True, retain_creature_subtypes=True, base_power=3, base_toughness=3,
    )
    return {"op": CHARACTERISTIC_OPERATION, "schema_version": 2, "card": "$source.zone_object",
            "characteristics": form.to_dict()}


def animation_dependencies(effects, target_schema, mechanics, cost):
    if cost and cost.get("text") != "{2}{R}{G}":
        from .temporary_land_forms import dependencies
        return dependencies(effects, target_schema, mechanics, cost)
    if (target_schema is not None or not cost or cost.get("text") != "{2}{R}{G}"
            or cost.get("mana") != {"B": 0, "C": 0, "G": 1, "GENERIC": 2, "R": 1, "U": 0, "W": 0}
            or any(type(amount) is not int for amount in cost["mana"].values())
            or len(effects) != 2 or effects[0] != animation_effect()):
        return ()
    required = fixed_resolution_characteristic_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=mechanics,
    )
    grant = effects[1]
    try:
        keywords, fragments = decode_temporary_ability_grant(grant)
    except (KeyError, TypeError, ValueError):
        return ()
    if (not required or grant["card"] != "$source.zone_object" or grant["printed_only"]
            or grant["exclude_source"] or keywords or len(fragments) != 1
            or fragments[0]["kind"] != "granted_triggered"
            or fragments[0]["value"]["event"] not in {"creature.attacks", "creature.attacks.self"}):
        return ()
    return (*required, TEMPORARY_QUOTED_GRANT_CAPABILITY)
