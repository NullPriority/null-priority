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
    if context.schema_version >= 6 and op == "exile_public_graveyard_card_result":
        from .public_zone import lower_exile_public_graveyard_card_result

        return lower_exile_public_graveyard_card_result(context, effect, targets)
    if (context.schema_version >= 6 and op == "destroy_all"
            and isinstance(effect.get("set"), dict)
            and ("mana_value_filter" in effect["set"]
                 or (isinstance(effect["set"].get("query"), dict)
                     and isinstance(effect["set"]["query"].get("state_predicate"), dict)
                     and "counter_absence" in effect["set"]["query"]["state_predicate"]))):
        return lower_mass_destruction_mode(context, effect, targets)
    if (context.schema_version >= 6 and op == "modify_all_matching_permanents_until_end_of_turn"
            and (isinstance(effect.get("power"), dict) or isinstance(effect.get("toughness"), dict))):
        dynamic = lower_dynamic_selection_modifier(context, effect, targets)
        return {
            "op": "modify_selection_dynamic",
            "predicate": dynamic["predicate"],
            "amount": dynamic["amount"],
            "keywords": dynamic["keywords"],
        }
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
    if op == "creature_power_damage":
        from .allocated_damage import lower_creature_power_damage

        lowered = lower_creature_power_damage(context, effect, targets)
        if lowered is not None:
            return lowered
    raise PackError(f"{op} lacks its exact bound source, current target roles, or operation result")


_CONTROLLER_RELATIONS = {"any": "any", "you": "context_controller", "opponents": "opponent"}


def lower_mana_value_filter(raw):
    """Validate and lower a fixed public mana-value filter bound."""
    from .predicates import _MANA_VALUE_COMPARISONS

    if (not isinstance(raw, dict) or set(raw) != {"schema_version", "comparison", "value"}
            or type(raw["schema_version"]) is not int or raw["schema_version"] != 1
            or type(raw["comparison"]) is not str or raw["comparison"] not in _MANA_VALUE_COMPARISONS
            or type(raw["value"]) is not int or not 0 <= raw["value"] < 2**32):
        raise PackError("mana-value filter requires a version-1 comparison and non-negative integer bound")
    return {raw["comparison"]: raw["value"]}


def _has_counter_absence(selector):
    query = selector.get("query") if isinstance(selector, dict) else None
    state_predicate = query.get("state_predicate") if isinstance(query, dict) else None
    return isinstance(state_predicate, dict) and "counter_absence" in state_predicate


def lower_mass_destruction_mode(context, effect, targets):
    """Lower a battlefield mass-destruction mode (mana_value_filter or counter_absence)."""
    from .predicates import lower_object_predicate

    ability = context.current_ability if context is not None else None
    if (context is None or context.schema_version < 4 or ability is None
            or targets or not isinstance(effect, dict) or effect.get("op") != "destroy_all"
            or effect.get("source") != "$source"
            or set(effect) - {"regeneration_prohibited"} != {"op", "set", "source"}):
        raise PackError("mass destruction mode requires an untargeted destroy_all effect")
    selector = effect["set"]
    has_counter_absence = _has_counter_absence(selector)
    source = (ability.event, ability.active_zone)
    activated_counter_sweep = (
        context.schema_version >= 6 and has_counter_absence
        and "mana_value_filter" not in (selector if isinstance(selector, dict) else {})
        and source == ("activate", "battlefield")
        and (ability.cost_schema or {}).get("sacrifice_source") is True
        and {"permanent.destroy.fixed_set", "state_query.permanent.counter_absence"} <= set(ability.capability_dependencies)
    )
    if source != ("resolve", "stack") and not activated_counter_sweep:
        raise PackError("mass destruction mode requires a resolving spell or admitted sacrifice sweep")
    if "regeneration_prohibited" not in effect:
        regeneration = "allowed"
    elif effect["regeneration_prohibited"] is True:
        regeneration = "prohibited"
    else:
        raise PackError("destruction regeneration marker requires explicit prohibition")
    base_keys = {"controller_relation", "target_controller", "query", "exclude_source"}
    if not isinstance(selector, dict) or set(selector) not in (base_keys, base_keys | {"mana_value_filter"}):
        raise PackError("mass destruction set has unsupported or missing selector fields")
    if selector["target_controller"] is not None or type(selector["exclude_source"]) is not bool:
        raise PackError("mass destruction set requires a public controller relation and boolean exclude_source")
    relation = _CONTROLLER_RELATIONS.get(selector["controller_relation"]) if type(selector["controller_relation"]) is str else None
    if relation is None:
        raise PackError("mass destruction set lacks a represented controller relation")
    if has_counter_absence and (
        context.schema_version < 6
        or "state_query.permanent.counter_absence" not in ability.capability_dependencies
    ):
        raise PackError("counter-absence mass destruction requires schema version 6+ and its capability dependency")
    predicate = lower_object_predicate(
        selector["query"],
        zones=["battlefield"],
        controller=relation,
        exclude_source=selector["exclude_source"],
        schema_version=context.schema_version,
        allow_counter_absence=has_counter_absence,
    )
    if "mana_value_filter" in selector:
        if "state_query.permanent.mana_value_filter" not in ability.capability_dependencies:
            raise PackError("mana-value mass destruction requires its capability dependency")
        predicate["mana_value"] = lower_mana_value_filter(selector["mana_value_filter"])
    return {"op": "destruction_batch", "batch": {"recipients": {"battlefield": {"predicate": predicate}}, "regeneration": regeneration}}


def lower_dynamic_selection_modifier(context, effect, targets):
    """Lower a resolving paired +X/+X public-maximum selection modifier.

    Pending parent wiring: Operation::ModifySelection in instruction.rs /
    effects.rs (consuming amounts::snapshot_maximum_stat) and instructions.py.
    """
    from .predicates import lower_object_predicate
    from .quantities import lower_modifier_keywords, lower_paired_stat_aggregate

    ability = context.current_ability if context is not None else None
    required_caps = {
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "quantity_expression.public_characteristic_aggregate",
        "quantity_expression.scalar_effect_amount",
    }
    if (context is None or context.schema_version < 4 or ability is None
            or (ability.event, ability.active_zone) != ("resolve", "stack")
            or targets or not isinstance(effect, dict)
            or set(effect) != {"op", "predicate", "power", "toughness", "keywords"}
            or effect["op"] != "modify_all_matching_permanents_until_end_of_turn"
            or not required_caps <= set(ability.capability_dependencies)):
        raise PackError("dynamic selection modifier lacks its exact resolving spell scope or capabilities")
    paired = lower_paired_stat_aggregate(effect["power"], effect["toughness"], schema_version=context.schema_version)
    keywords = lower_modifier_keywords(effect["keywords"], schema_version=context.schema_version)
    predicate = lower_object_predicate(effect["predicate"], zones=["battlefield"], schema_version=context.schema_version)
    return {
        "op": "modify_selection",
        "predicate": predicate,
        "amount": paired["amount"],
        "keywords": keywords,
    }
