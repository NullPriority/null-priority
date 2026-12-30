"""Lower the two announced damage amount contracts through the same batch owner."""

from .context import PackError


_DAMAGEABLE = {
    "categories": ["player", "permanent"],
    "predicate": "damageable",
    "zones": ["player", "battlefield"],
}


def lower(context, effect):
    ability = context.current_ability
    if effect.get("op") != "damage_fixed_set" or (
        "announced_allocation" not in effect and "multikicker_target_spell_version" not in effect
    ):
        return None
    if (ability is None or (ability.event, ability.active_zone) != ("resolve", "stack")
            or len(ability.effects) != 1 or ability.effects[0] != effect):
        raise PackError("allocated damage needs its exact single resolving spell body")
    if effect.get("announced_allocation") is True:
        total = effect.get("amount")
        schema = ability.target_schema
        if (type(total) is not int or total not in (2, 3)
                or effect != {"op": "damage_fixed_set", "source": "$source",
                              "amount": total, "announced_allocation": True}
                or not isinstance(schema, dict) or set(schema) != {"damage_allocation", "groups"}
                or schema["groups"] != [{**_DAMAGEABLE, "min": 1, "max": total}]
                or schema["damage_allocation"] != {"schema_version": 1, "total": total}
                or type(schema["damage_allocation"]["schema_version"]) is not int
                or type(schema["damage_allocation"]["total"]) is not int
                or type(schema["groups"][0]["min"]) is not int or type(schema["groups"][0]["max"]) is not int
                or "damage.batch.announced_allocation" not in ability.capability_dependencies):
            raise PackError("divided damage requires its authored fixed total and exact damageable target group")
        return {"op": "allocated_damage", "allocation": {"kind": "split", "group": 0, "total": total}}

    schema = ability.target_schema
    if (effect != {"op": "damage_fixed_set", "source": "$source", "multikicker_target_spell_version": 1}
            or type(effect.get("multikicker_target_spell_version")) is not int
            or not isinstance(schema, dict) or set(schema) != {*_DAMAGEABLE, "multikicker_target_cost"}
            or any(schema[key] != value for key, value in _DAMAGEABLE.items())
            or not {"casting.multikicker.fixed_mana", "target.cardinality.multikicker_distinct"}
                   <= set(ability.capability_dependencies)):
        raise PackError("multikicker damage lacks its authored X and exact distinct target cohort")
    paid_targets = schema["multikicker_target_cost"]
    if (not isinstance(paid_targets, dict) or set(paid_targets) != {"instance_id", "requirements", "schema_version"}
            or type(paid_targets["instance_id"]) is not str or not paid_targets["instance_id"]
            or type(paid_targets["schema_version"]) is not int or paid_targets["schema_version"] != 1
            or paid_targets["requirements"] != {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
            or any(type(value) is not int for value in paid_targets["requirements"].values())
            or not context.record.mana_cost.startswith("{X}")):
        raise PackError("multikicker damage cannot invent a variable amount or paid extra-target price")
    # The Actions producer must use this same authored instance for the quote,
    # selected-target validation and the sealed paid multikicker count.
    slot = context.addon_slot(paid_targets["instance_id"])
    if type(slot) is not int or not 0 <= slot < 2**16:
        raise PackError("multikicker damage lacks its authenticated announced add-on slot")
    return {"op": "allocated_damage", "allocation": {"kind": "multi_kicker_each",
            "group": 0, "kicker_slot": slot, "amount": {"captured": "announced_x"}}}
