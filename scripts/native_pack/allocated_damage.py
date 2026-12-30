"""Lower the two announced damage amount contracts through the same batch owner."""

from .context import PackError, is_u16, is_version_one


_DAMAGEABLE = {
    "categories": ["player", "permanent"],
    "predicate": "damageable",
    "zones": ["player", "battlefield"],
}


def _is_resolving_spell(ability):
    return ability is not None and (ability.event, ability.active_zone) == ("resolve", "stack")


def lower(context, effect):
    ability = context.current_ability
    if effect.get("op") != "damage_fixed_set" or (
        "announced_allocation" not in effect and "multikicker_target_spell_version" not in effect
    ):
        return None
    if (not _is_resolving_spell(ability)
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
                or not is_version_one(schema["damage_allocation"]["schema_version"])
                or type(schema["damage_allocation"]["total"]) is not int
                or type(schema["groups"][0]["min"]) is not int or type(schema["groups"][0]["max"]) is not int
                or "damage.batch.announced_allocation" not in ability.capability_dependencies):
            raise PackError("divided damage requires its authored fixed total and exact damageable target group")
        return {"op": "allocated_damage", "allocation": {"kind": "split", "group": 0, "total": total}}

    schema = ability.target_schema
    if (effect != {"op": "damage_fixed_set", "source": "$source", "multikicker_target_spell_version": 1}
            or not is_version_one(effect.get("multikicker_target_spell_version"))
            or not isinstance(schema, dict) or set(schema) != {*_DAMAGEABLE, "multikicker_target_cost"}
            or any(schema[key] != value for key, value in _DAMAGEABLE.items())
            or not {"casting.multikicker.fixed_mana", "target.cardinality.multikicker_distinct"}
                   <= set(ability.capability_dependencies)):
        raise PackError("multikicker damage lacks its authored X and exact distinct target cohort")
    paid_targets = schema["multikicker_target_cost"]
    if (not isinstance(paid_targets, dict) or set(paid_targets) != {"instance_id", "requirements", "schema_version"}
            or type(paid_targets["instance_id"]) is not str or not paid_targets["instance_id"]
            or not is_version_one(paid_targets["schema_version"])
            or paid_targets["requirements"] != {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
            or any(type(value) is not int for value in paid_targets["requirements"].values())
            or not context.record.mana_cost.startswith("{X}")):
        raise PackError("multikicker damage cannot invent a variable amount or paid extra-target price")
    # The Actions producer must use this same authored instance for the quote,
    # selected-target validation and the sealed paid multikicker count.
    slot = context.addon_slot(paid_targets["instance_id"])
    if not is_u16(slot):
        raise PackError("multikicker damage lacks its authenticated announced add-on slot")
    return {"op": "allocated_damage", "allocation": {"kind": "multi_kicker_each",
            "group": 0, "kicker_slot": slot, "amount": {"captured": "announced_x"}}}


_FIGHTER_ROLE = {
    "id": "fighter",
    "count": 1,
    "categories": ["permanent"],
    "zones": ["battlefield"],
    "controller_relation": "you",
    "types_any": ["creature"],
}
_BITE_RECIPIENT_ROLE = {
    "id": "recipient",
    "count": 1,
    "categories": ["permanent"],
    "zones": ["battlefield"],
    "controller_relation": "opponent",
    "types_any": ["creature", "planeswalker"],
}
_TRAMPLE_RECIPIENT_ROLE = {
    "id": "recipient",
    "count": 1,
    "categories": ["permanent"],
    "zones": ["battlefield"],
    "controller_relation": "opponent",
    "types_any": ["creature"],
}
_FIGHT_OPPONENT_ROLE = {
    "id": "opponent",
    "count": 1,
    "categories": ["permanent"],
    "zones": ["battlefield"],
    "controller_relation": "opponent",
    "types_any": ["creature"],
}

_BITE_SCHEMA = {"groups": [_FIGHTER_ROLE, _BITE_RECIPIENT_ROLE]}
_TRAMPLE_BITE_SCHEMA = {"groups": [_FIGHTER_ROLE, _TRAMPLE_RECIPIENT_ROLE]}
_FIGHT_SCHEMA = {"groups": [_FIGHTER_ROLE, _FIGHT_OPPONENT_ROLE], "globally_distinct": True}


def _active_scope(context, ability):
    """Return (effects, target_schema) for the current spell body or modal branch."""
    mode = getattr(context, "current_mode", None)
    if mode is None:
        return ability.effects, ability.target_schema
    if (type(mode) is not int or mode < 0
            or not isinstance(ability.target_schema, dict)
            or not isinstance(ability.target_schema.get("modes"), dict)):
        raise PackError("grouped creature damage mode lacks its authored branch")
    branch = ability.target_schema["modes"].get(f"mode_{mode + 1}")
    if not isinstance(branch, dict) or not isinstance(branch.get("effects"), list):
        raise PackError("grouped creature damage mode lacks its authored effects")
    branch_schema = {k: v for k, v in branch.items() if k not in {"effects", "mechanics"}}
    return branch["effects"], branch_schema


def lower_grouped_target_roles(context, schema):
    """Normalize exact two-role creature-damage schemas without dropping constraints."""
    if context is None or context.schema_version < 4 or not isinstance(schema, dict):
        return None
    if schema == _BITE_SCHEMA:
        groups = (_FIGHTER_ROLE, _BITE_RECIPIENT_ROLE)
    elif schema == _FIGHT_SCHEMA:
        groups = (_FIGHTER_ROLE, _FIGHT_OPPONENT_ROLE)
    elif schema == _TRAMPLE_BITE_SCHEMA:
        groups = (_FIGHTER_ROLE, _TRAMPLE_RECIPIENT_ROLE)
    else:
        return None
    from .targets import lower as lower_target

    return [
        target
        for group in groups
        for target in lower_target(context, {key: value for key, value in group.items() if key != "id"})
    ]


def lower_creature_power_damage(context, effect, targets):
    """Lower exact two-role bite, fight, or trample-excess creature-power damage."""
    if context is None or context.schema_version < 4 or effect.get("op") != "creature_power_damage":
        return None
    ability = context.current_ability
    if not _is_resolving_spell(ability):
        raise PackError("creature power damage needs its exact resolving spell body")
    effects, schema = _active_scope(context, ability)
    if len(effects) != 1 or effects[0] != effect or len(targets) != 2:
        raise PackError("creature power damage requires one instruction and two exact roles")
    capabilities = set(ability.capability_dependencies)
    if (effect == {
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$target.0",
            "source_lki": None,
            "target": "$target.1",
            "target_must_be_creature": False,
        }
            and effect["target_must_be_creature"] is False
            and schema == _BITE_SCHEMA):
        return {"op": "creature_power_damage", "source": 0, "recipient": 1, "mode": "one_sided"}
    if (effect == {
            "op": "creature_power_damage",
            "kind": "fight",
            "source": "$target.0",
            "source_lki": None,
            "target": "$target.1",
            "target_must_be_creature": True,
        }
            and effect["target_must_be_creature"] is True
            and schema == _FIGHT_SCHEMA
            and {"damage.creature_power.fixed_interaction", "target.revalidate_resolution"} <= capabilities):
        return {"op": "creature_power_damage", "source": 0, "recipient": 1, "mode": "fight"}
    if effect.get("kind") == "target_creature_power_trample_excess":
        from quorune.creature_power_damage_model import (
            TRAMPLE_BITE_DEPENDENCIES,
            trample_bite_effect,
            validate_trample_bite,
        )

        try:
            validate_trample_bite(effect)
        except (TypeError, ValueError) as error:
            raise PackError(f"trample-excess damage rejected: {error}") from error
        if (effect != trample_bite_effect()
                or schema != _TRAMPLE_BITE_SCHEMA
                or not set(TRAMPLE_BITE_DEPENDENCIES) <= capabilities):
            raise PackError("trample-excess damage lacks its exact two roles or capabilities")
        return {"op": "creature_power_damage", "source": 0, "recipient": 1, "mode": "trample_excess"}
    return None


def lower_created_token_fights(context, effect, targets):
    """Lower the closed untargeted create-token-and-fight-opponents spell contract.

    Emits a canonical token-cohort descriptor for the parent's runtime wiring
    onto combat::creature_damage::prepare_fight_cohort (not yet an Operation arm).
    """
    from quorune.rules.created_token_fights import (
        created_token_fight_payload_dependencies,
        uses_created_token_fights,
    )

    if context is None or context.schema_version < 6 or not uses_created_token_fights(effect):
        return None
    ability = context.current_ability
    if (not _is_resolving_spell(ability) or targets
            or ability.target_schema is not None
            or ability.cost_schema is not None
            or len(ability.effects) != 1
            or ability.effects[0] != effect):
        raise PackError("created-token fight requires one untargeted resolving spell")
    try:
        required = set(created_token_fight_payload_dependencies(effect))
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"created-token fight payload rejected: {error}") from error
    if not required <= set(ability.capability_dependencies):
        raise PackError("created-token fight lacks its required closed capabilities")
    from .tokens import lower_fixed_creature_token

    token = {"op": "create_token", "controller": "$controller", "quantity": 1, **effect["token"]}
    lowered = lower_fixed_creature_token(context, token)
    if lowered is None:
        raise PackError("created-token fight lacks its closed fixed creature token definition")
    return {"op": "create_token_fight_opponents", "token": lowered["token"]}
