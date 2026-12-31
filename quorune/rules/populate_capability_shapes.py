"""Validate fixed Populate instructions and their source-bound trigger contract."""

from typing import Mapping

from ..fixed_token_production import FIXED_TOKEN_COPY_CAPABILITY_ID


def source_bound_populate_capabilities(effect):
    from ..fixed_token_production import source_bound_populate_effect
    from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES

    if (not isinstance(effect, Mapping) or effect != source_bound_populate_effect()
            or type(effect["schema_version"]) is not int):
        raise ValueError("Source-bound Populate requires exactly its separate haste and next-end-step result")
    return (FIXED_TOKEN_COPY_CAPABILITY_ID, "continuous.resolution.fixed_keyword_zone_object",
            "trigger.delayed.fixed_object_action", "trigger.placement.apnap", "zone.move.fixed_public_set",
            *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Haste"])


def source_bound_populate_runtime_dependencies(program):
    from ..fixed_token_production import uses_source_bound_populate
    from .effect_shape_walkers import nested_effects

    if any(uses_source_bound_populate(effect) for effect in nested_effects(program.effects)):
        from ..replacement.immutable import thaw_value

        condition = {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "beginning_combat"},
        ]}
        if (len(program.effects) != 1 or program.target_schema is not None or program.cost_schema is not None
                or program.handlers or program.destination is not None or program.trigger_limit is not None
                or program.requires_arbiter or (program.event, program.active_zone) != ("step.begin", "battlefield")
                or thaw_value(program.event_condition) != condition):
            raise ValueError("Source-bound Populate requires its complete untargeted beginning-of-combat trigger")
        return source_bound_populate_capabilities(program.effects[0])
    return ()


def populate_node_capabilities(effect, target_schema, mechanics, required_copy_mechanics):
    """Keep versioned, attacking and ordinary Populate shapes disjoint."""
    if effect.get("op") != "populate" or target_schema is not None or not required_copy_mechanics.issubset(mechanics):
        return ()
    if "schema_version" in effect:
        from ..fixed_token_production import ANNOUNCED_POPULATE_CAPABILITY, announced_populate_count, uses_source_bound_populate
        from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY

        try:
            if uses_source_bound_populate(effect):
                return source_bound_populate_capabilities(effect)
            announced_populate_count(effect)
        except (TypeError, ValueError, KeyError):
            return ()
        return (FIXED_TOKEN_COPY_CAPABILITY_ID, ANNOUNCED_POPULATE_CAPABILITY, DECLARED_AMOUNT_CAPABILITY)
    if "attacking" in effect:
        from .attacking_token_results import ATTACKING_TOKEN_CAPABILITY, ATTACKING_TOKEN_MECHANIC

        if set(effect) == {"op", "attacking"} and effect["attacking"] is True and ATTACKING_TOKEN_MECHANIC in mechanics:
            return (FIXED_TOKEN_COPY_CAPABILITY_ID, ATTACKING_TOKEN_CAPABILITY, "combat.entry.lifecycle.fixed_public")
        return ()
    return (FIXED_TOKEN_COPY_CAPABILITY_ID,) if set(effect) == {"op"} else ()
