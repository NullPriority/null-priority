"""Exact source-bound conditional children for the shared instruction producer."""

from .context import PackError
from .costs import lower_spell


_KICKED_KEYS = {
    "op", "schema_version", "player", "cast_fact", "condition", "effects",
    "mechanic_ids", "prefix_mechanic_ids",
}


def lower(context, effect, targets):
    if context is None or context.schema_version < 4:
        return None
    op = effect.get("op")
    if op in ("exile_permanent", "life"):
        retained = _lower_retained_target_life(context, effect, targets)
        if retained is not None:
            return retained
    if op in ("reanimate", "tap", "creature_power_damage"):
        return _lower_target_event(context, effect, targets)
    if op != "apply_if_public_condition":
        return None
    from .instructions import lower as lower_instruction

    ability = context.current_ability
    index = context.current_instruction_index
    if (ability is None or ability.event != "resolve" or ability.active_zone != "stack"
            or set(effect) != _KICKED_KEYS or type(effect["schema_version"]) is not int
            or effect["schema_version"] != 2 or effect["player"] != "$controller"
            or effect["cast_fact"] != "$context.kicked"
            or not isinstance(effect["condition"], dict)
            or effect["condition"] != {"kind": "kicked_cast", "schema_version": 1}
            or type(effect["condition"]["schema_version"]) is not int
            or type(index) is not int or not 1 <= index < len(ability.effects)
            or ability.effects[index] != effect or len(targets) != 1):
        raise PackError("conditional branch needs its exact kicked spell, source and preceding target scope")
    costs = lower_spell(context, ability)
    if costs is None or costs.get("kicker") is None:
        raise PackError("conditional branch references an undeclared kicker payment")
    if (effect["prefix_mechanic_ids"] != ["return-to-owner-hand", "cr-115-targets"]
            or effect["mechanic_ids"] != ["cr-121-drawing-a-card"]
            or ability.effects[index - 1] != {"op": "bounce", "card": "$target.0"}):
        raise PackError("kicked branch does not bind the represented return-to-hand sequence")
    children = effect["effects"]
    if (not isinstance(children, list) or len(children) != 1 or not isinstance(children[0], dict)
            or children[0].get("op") != "draw"):
        raise PackError("kicked branch lacks its represented private draw child")
    child = lower_instruction(context.for_child("then", 0), children[0], [])
    if child is None:
        raise PackError("kicked draw child is outside the admitted fixed form")
    return {"op": "conditional", "condition": "paid_kicker", "then_body": [child], "else_body": []}


_EXILE_TARGET = {"card": "$target.0", "op": "exile_permanent"}
_GAIN_DEPARTED_POWER = {
    "op": "life",
    "player": {"index": 0, "kind": "target_controller_information", "schema_version": 1},
    "delta": {
        "binding_id": None, "characteristic": "power", "coefficient": 1, "history_fact": None,
        "kind": "scalar_effect_amount", "origin": "target_characteristic", "schema_version": 1,
    },
}


def _lower_retained_target_life(context, effect, targets):
    if effect.get("op") == "life" and not isinstance(effect.get("player"), dict):
        return None
    ability = context.current_ability
    index = context.current_instruction_index
    from .instructions import _creature_target

    if (ability is None or (ability.event, ability.active_zone) != ("resolve", "stack")
            or not _creature_target(targets)
            or list(ability.effects) != [_EXILE_TARGET, _GAIN_DEPARTED_POWER]
            or type(index) is not int or index not in (0, 1) or ability.effects[index] != effect
            or not {"permanent.exile.effect", "life.change.effect", "resolution.target_controller_information",
                    "quantity_expression.scalar_effect_amount", "target.revalidate_resolution"}
                   <= set(ability.capability_dependencies)):
        raise PackError("target-controller life needs the exact preceding exile and retained creature power")
    gain = ability.effects[1]
    if (any(type(gain["player"][key]) is not int for key in ("index", "schema_version"))
            or any(type(gain["delta"][key]) is not int for key in ("coefficient", "schema_version"))):
        raise PackError("target-controller power and recipient use typed numeric identities")
    if index == 0:
        return {"op": "exile", "target": 0}
    return {"op": "gain_life_amount", "recipient": {"target_controller": {"slot": 0}},
            "amount": {"captured": {"prior_zone_target_stat": {"slot": 0, "characteristic": "power"}}}}


def _lower_target_event(context, effect, targets):
    ability = context.current_ability
    if ability is None:
        raise PackError("target event needs its exact bound source")
    source = ability.event, ability.active_zone
    capabilities = set(ability.capability_dependencies)
    op = effect["op"]
    if (op == "tap" and source == ("permanent.enter.self", "battlefield")
            and effect == {"op": "tap", "card": "$target.0"} and len(targets) == 1
            and {"permanent.tap.effect", "target.revalidate_resolution"} <= capabilities
            and ability.target_schema == {"categories": ["permanent"], "controller_relation": "opponent",
                                          "count": 1, "types_any": ["creature"], "zones": ["battlefield"]}):
        return {"op": "tap_target", "target": 0}
    if (op == "reanimate" and source == ("resolve", "stack")
            and effect == {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False}
            and effect["tapped"] is False and len(targets) == 1 and "zone.reanimate.fixed_target" in capabilities
            and ability.target_schema == {"categories": ["card"], "count": 1, "mana_value_max": 3,
                                          "owner_relation": "you", "types_any": ["creature"], "zones": ["graveyard"]}):
        return {"op": "reanimate", "target": 0}
    if (op == "creature_power_damage" and source == ("resolve", "stack") and len(targets) == 2
            and len(ability.effects) == 1 and effect == {
               "op": "creature_power_damage", "kind": "bite", "source": "$target.0",
               "source_lki": None, "target": "$target.1", "target_must_be_creature": False,
            } and effect["target_must_be_creature"] is False
            and ability.target_schema == {"groups": [
                {"categories": ["permanent"], "controller_relation": "you", "count": 1, "id": "fighter",
                 "types_any": ["creature"], "zones": ["battlefield"]},
                {"categories": ["permanent"], "controller_relation": "opponent", "count": 1, "id": "recipient",
                 "types_any": ["creature", "planeswalker"], "zones": ["battlefield"]},
            ]}):
        return {"op": "creature_power_damage", "source": 0, "recipient": 1, "mode": "one_sided"}
    raise PackError(f"{op} lacks its exact bound source, current target roles, or operation result")
