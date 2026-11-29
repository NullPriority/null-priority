"""Closed untap and temporary grant whose child reads original-source power."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_CAPABILITY, CREATURE_POWER_DAMAGE_LKI_CONTEXT, CREATURE_POWER_DAMAGE_OPERATION,
)
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..replacement.immutable import FrozenMap
from .temporary_ability_grant import TEMPORARY_QUOTED_GRANT_CAPABILITY, decode_temporary_ability_grant


CAPABILITY = "continuous.ability.untap_and_temporary_tap_damage"
MECHANIC = "untap-and-temporary-tap-damage"
TEMPLATE = "untap-and-temporary-tap-damage-v1"
CHILD_TEMPLATE = "self-tap-optional-creature-power-damage-v1"
KEYWORDS = ("Hexproof", "Reach")
PARENT_TARGET = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
CHILD_TARGET = {"groups": [{"id": "recipient", "zones": ["battlefield"], "categories": ["permanent"],
                            "types_any": ["creature"], "controller_relation": "any", "min": 0, "max": 1}]}
CHILD_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
UNTAP_EFFECT = {"op": "untap", "card": "$target.0"}


def source_tap_power_damage_effect():
    return {"op": CREATURE_POWER_DAMAGE_OPERATION, "kind": "bite", "source": "$source", "target": "$target.0",
            "target_must_be_creature": True, "source_lki": "$context." + CREATURE_POWER_DAMAGE_LKI_CONTEXT}


def untap_tap_damage_node_capabilities(effects, target_schema, cost_schema):
    if (cost_schema is not None or len(effects) != 2 or FrozenMap(target_schema or {}) != FrozenMap(PARENT_TARGET)
            or type(target_schema.get("count")) is not int or FrozenMap(effects[0]) != FrozenMap(UNTAP_EFFECT)):
        return ()
    grant = effects[1]
    try:
        keywords, fragments = decode_temporary_ability_grant(grant)
    except (TypeError, ValueError, KeyError):
        return ()
    if (keywords != KEYWORDS or grant["card"] != "$target.0" or grant["exclude_source"] or grant["printed_only"]
            or len(fragments) != 1 or fragments[0]["kind"] != "granted_triggered"
            or fragments[0]["value"]["event"] != "permanent.tap"):
        return ()
    return (CAPABILITY, TEMPORARY_QUOTED_GRANT_CAPABILITY, "permanent.untap.effect",
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution",
            *(cap for keyword in KEYWORDS for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]))


def untap_tap_damage_program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and MECHANIC not in program.coverage
            and CAPABILITY not in program.capability_dependencies):
        return ()
    dependencies = untap_tap_damage_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if (not dependencies or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Untap and tap damage require their complete targeted spell result")
    return dependencies


def source_tap_power_damage_child_is_closed(child):
    return ((child.event, child.active_zone) == ("permanent.tap", "battlefield")
            and FrozenMap(child.event_condition or {}) == FrozenMap(CHILD_CONDITION)
            and FrozenMap(child.target_schema or {}) == FrozenMap(CHILD_TARGET)
            and tuple(FrozenMap(value) for value in child.effects) == (FrozenMap(source_tap_power_damage_effect()),))


def validate_untap_tap_damage_child(parent, lookup):
    if not untap_tap_damage_program_dependencies(parent):
        return
    fragment = parent.effects[1]["ability_fragments"][0]["value"]
    child = lookup(fragment["semantic_key"])
    if (child is None or child.oracle_id != parent.oracle_id or child.ability_id != fragment["ability_id"]
            or not source_tap_power_damage_child_is_closed(child)
            or child.handlers or child.cost_schema is not None or child.trigger_limit is not None
            or child.provenance.get("granted_only") is not True
            or "granted_triggered_ability" not in child.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE in child.coverage
            or CREATURE_POWER_DAMAGE_CAPABILITY not in child.capability_dependencies):
        raise ValueError("Untap and tap damage require the original optional self-tap power-damage child")
