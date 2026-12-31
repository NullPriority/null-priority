from __future__ import annotations

"""Strict CardProgram capability shape for ordinary printed Crew."""

from typing import Any, Iterable, Mapping, Sequence

from ..crew import CREW_CAPABILITY_ID, CREW_MECHANIC_ID, RESOLVED_CREW_EVENT, RESOLVED_CREW_CAPABILITY
from ..saddle import SADDLE_CAPABILITY, SADDLE_OPERATION


VEHICLE_ANIMATION_CAPABILITY = "continuous.resolution.target_vehicle_animation"
VEHICLE_ANIMATION_MECHANIC = "fixed-targeted-vehicle-animation"
SELF_VEHICLE_ANIMATION_MECHANIC = "fixed-self-vehicle-animation"
VEHICLE_ANIMATION_OPERATION = "add_types_until_end_of_turn"


def vehicle_animation_effect() -> dict[str, Any]:
    return {"op": VEHICLE_ANIMATION_OPERATION, "card": "$target.0", "types": ["Artifact", "Creature"]}


def self_vehicle_animation_effect() -> dict[str, Any]:
    return {"op": VEHICLE_ANIMATION_OPERATION, "card": "$source.zone_object", "types": ["Artifact", "Creature"]}


def self_vehicle_animation_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (SELF_VEHICLE_ANIMATION_MECHANIC not in mechanic_ids or target_schema is not None
            or len(effects) != 1):
        return ()
    from ..replacement.immutable import thaw_value

    if thaw_value(effects[0]) != self_vehicle_animation_effect():
        return ()
    return ("continuous.resolution.fixed_characteristics_until_end_of_turn",)


def vehicle_animation_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (VEHICLE_ANIMATION_MECHANIC not in mechanic_ids or len(effects) != 1
            or not isinstance(target_schema, Mapping)):
        return ()
    from ..replacement.immutable import thaw_value

    if thaw_value(effects[0]) != vehicle_animation_effect():
        return ()
    schema = thaw_value(target_schema)
    cardinality = {"up_to": 1} if "up_to" in schema else {"count": 1}
    field = next(iter(cardinality))
    base = {"zones": ["battlefield"], "categories": ["permanent"], "subtypes_any": ["vehicle"], **cardinality}
    if type(schema.get(field)) is not int or schema not in (
        base, {**base, "controller_relation": "you"}, {**base, "controller_relation": "you", "source_exclusion": True},
    ):
        return ()
    if "source_exclusion" in schema and schema["source_exclusion"] is not True:
        return ()
    return (
        VEHICLE_ANIMATION_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "target.permanent.characteristic_predicate", "target.revalidate_resolution",
    )


def vehicle_animation_runtime_dependencies(program):
    matched = any(effect.get("op") == VEHICLE_ANIMATION_OPERATION and effect.get("card") == "$target.0"
                  for effect in program.effects)
    if not matched and VEHICLE_ANIMATION_CAPABILITY not in program.capability_dependencies:
        return ()
    owned = vehicle_animation_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                               mechanic_ids=program.coverage)
    if not owned:
        raise ValueError("Vehicle animation requires its exact target and continuous type change")
    return owned


FIRST_CREW_DRAW_CAPABILITY = "trigger.result.first_resolved_crew_combat_draw"
FIRST_CREW_DRAW_TEMPLATE = "first-resolved-crew-combat-draw-v1"
FIRST_CREW_DRAW_CAPABILITIES = (
    FIRST_CREW_DRAW_CAPABILITY, "activation.crew.fixed_power", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "continuous.ability.temporary_quoted_grant",
    "continuous.resolution.fixed_characteristics_until_end_of_turn", "zone.draw.library_to_hand",
    "trigger.event.normalized_damage",
)
FIRST_CREW_DRAW_CHILD_CONDITION = {
    "all": [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
    ],
}


def first_crew_draw_condition(count):
    if type(count) is not int or count < 1:
        raise ValueError("First Crew combat draw requires a fixed positive creature count")
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "first_crew_this_turn", "op": "eq", "value": True},
        {"field": "crew_paid_creature_count", "op": "eq", "value": count},
    ]}


def first_crew_draw_grant(fragment):
    return {
        "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 7,
        "card": "$source.zone_object", "ability_fragments": [fragment],
        "keywords": [], "exclude_source": False, "printed_only": False,
    }


def first_crew_draw_runtime_dependencies(program):
    from ..replacement.immutable import thaw_value
    from .temporary_ability_grant import decode_temporary_ability_grant

    condition = thaw_value(program.event_condition) or {}
    filters = condition.get("all", ()) if isinstance(condition, Mapping) else ()
    uses = (program.provenance.get("template_id") == FIRST_CREW_DRAW_TEMPLATE
        or FIRST_CREW_DRAW_CAPABILITY in program.capability_dependencies
        or (program.event == RESOLVED_CREW_EVENT
            and any(effect.get("op") == "apply_source_characteristics_until_end_of_turn" for effect in program.effects)
            and any(isinstance(term, Mapping) and term.get("field") == "first_crew_this_turn" for term in filters)))
    if not uses:
        return ()
    if (program.event != RESOLVED_CREW_EVENT or program.active_zone != "battlefield"
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or len(program.effects) != 1 or len(filters) != 3):
        raise ValueError("The first Crew grant requires its original battlefield trigger")
    count = filters[2].get("value") if isinstance(filters[2], Mapping) else None
    effect, = program.effects
    if condition != first_crew_draw_condition(count):
        raise ValueError("The first Crew grant lost its actual first resolution or crew count")
    keywords, fragments = decode_temporary_ability_grant(effect)
    if (keywords or len(fragments) != 1 or fragments[0].get("kind") != "granted_triggered"
            or fragments[0]["value"].get("event") != "damage.dealt.self"
            or thaw_value(effect) != first_crew_draw_grant(thaw_value(fragments[0]))):
        raise ValueError("First Crew supports one source-relative temporary combat damage trigger")
    return FIRST_CREW_DRAW_CAPABILITIES


def validate_first_crew_draw_child(program, lookup):
    from ..replacement.immutable import thaw_value

    if program is None or not first_crew_draw_runtime_dependencies(program):
        return
    fragment = program.effects[0]["ability_fragments"][0]["value"]
    child = lookup(fragment["semantic_key"])
    if (child is None or child.oracle_id != program.oracle_id or child.ability_id != fragment["ability_id"]
            or "granted_triggered_ability" not in child.coverage or child.handlers
            or (child.event, child.active_zone) != ("damage.dealt.self", "battlefield")
            or child.target_schema is not None or child.cost_schema is not None
            or thaw_value(child.event_condition) != FIRST_CREW_DRAW_CHILD_CONDITION
            or len(child.effects) != 1):
        raise ValueError("First Crew requires its independently registered source combat draw")
    instruction = child.effects[0]
    count = instruction.get("count")
    if (type(count) is not int or count < 1 or instruction != {
            "op": "draw", "player": "$controller", "count": count, "private": True,
    }):
        raise ValueError("First Crew requires one fixed private controller draw")


CONTRIBUTOR_BONUS_EVENT = "permanent.tap"
CONTRIBUTOR_BONUS_CAPABILITY = "trigger.result.crew_saddle_contributor_bonus"
CONTRIBUTOR_BONUS_MECHANIC = "crew-saddle-contributor-bonus"
CONTRIBUTOR_BONUS_TEMPLATE = "crew-saddle-contributor-bonus-v1"


def contributor_bonus_condition(*, include_saddle: bool):
    if type(include_saddle) is not bool:
        raise ValueError("Expected a closed contributor scope")
    terms = [{"field": "card", "op": "eq", "value": "$source.ref"}]
    if include_saddle:
        terms.extend((
            {"field": "power_cost_kind", "op": "in", "value": ["crew", "saddle"]},
            {"field": "main_phase_power_cost", "op": "eq", "value": True},
        ))
    else:
        terms.append({"field": "power_cost_kind", "op": "eq", "value": "crew"})
    return {"all": terms}


def contributor_bonus_effect(*, power, toughness, keywords):
    from ..compiler.fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
    from ..event_counter_reference import POWER_COST_PERMANENT

    template = FixedSourceCharacteristicsTemplate(
        "permanent", power=power, toughness=toughness, keywords=tuple(name.title() for name in keywords),
    )
    return {**template.effects[0], "card": POWER_COST_PERMANENT}


def contributor_bonus_dependencies(*, condition, effects):
    """Admit only the represented pairing of cost scope and fixed layer components."""
    from ..keyword_capability_model import FIXED_KEYWORD_CAPABILITIES
    from ..replacement.immutable import immutable_fingerprint

    if len(effects) != 1:
        raise ValueError("A contributor grants one temporary characteristic effect")
    main = immutable_fingerprint(condition) == immutable_fingerprint(contributor_bonus_condition(include_saddle=True))
    if not main and immutable_fingerprint(condition) != immutable_fingerprint(
        contributor_bonus_condition(include_saddle=False)
    ):
        raise ValueError("Expected a source-bound Crew or main-phase contributor")
    shapes = ((0, 0, ("flying",)), (2, 0, ("trample",))) if main else (
        (0, 0, ("first strike",)), (0, 0, ("haste",)), (1, 1, ()),
    )
    for power, toughness, keywords in shapes:
        candidate = contributor_bonus_effect(power=power, toughness=toughness, keywords=keywords)
        if immutable_fingerprint(effects[0]) == immutable_fingerprint(candidate):
            return (
                CONTRIBUTOR_BONUS_CAPABILITY, CREW_CAPABILITY_ID, *((SADDLE_CAPABILITY,) if main else ()),
                "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
                "resolution.event_object.fixed_result", "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                *(owner for keyword in candidate["keywords"] for owner in FIXED_KEYWORD_CAPABILITIES[keyword]),
            )
    raise ValueError("Contributor result or paid permanent changed")


def contributor_bonus_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..event_counter_reference import POWER_COST_PERMANENT
    from .effect_shape_walkers import nested_effects

    if (CONTRIBUTOR_BONUS_CAPABILITY not in program.capability_dependencies
            and CONTRIBUTOR_BONUS_MECHANIC not in program.coverage
            and program.provenance.get("template_id") != CONTRIBUTOR_BONUS_TEMPLATE
            and not any(row.get("card") == POWER_COST_PERMANENT for row in nested_effects(program.effects))):
        return ()
    if (program.event != CONTRIBUTOR_BONUS_EVENT or program.active_zone != "battlefield"
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or program.provenance.get("template_id") != CONTRIBUTOR_BONUS_TEMPLATE
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, CONTRIBUTOR_BONUS_MECHANIC} <= set(program.coverage)):
        raise ValueError("Expected the original untargeted battlefield contributor trigger")
    return contributor_bonus_dependencies(condition=program.event_condition, effects=program.effects)


def resolved_crew_runtime_dependencies(program):
    if owned := contributor_bonus_runtime_dependencies(program):
        return owned
    if owned := first_crew_draw_runtime_dependencies(program):
        return owned
    from .temporary_self_copy import is_versioned_self_copy, temporary_self_copy_runtime_dependencies

    if program.event == RESOLVED_CREW_EVENT and any(is_versioned_self_copy(effect) for effect in program.effects):
        return temporary_self_copy_runtime_dependencies(program)
    if program.event != RESOLVED_CREW_EVENT and RESOLVED_CREW_CAPABILITY not in program.capability_dependencies:
        return ()
    required = vehicle_animation_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                                    mechanic_ids=program.coverage)
    if (program.event != RESOLVED_CREW_EVENT or program.active_zone != "battlefield" or not required
            or program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
            or program.target_schema.get("source_exclusion") is not True):
        raise ValueError("Resolved Crew trigger requires its current source and the closed other Vehicle role")
    return (RESOLVED_CREW_CAPABILITY, *required)


def is_closed_vehicle_animation_program(program):
    owned = vehicle_animation_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                               mechanic_ids=program.coverage)
    if not owned:
        owned = self_vehicle_animation_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                                         mechanic_ids=program.coverage)
    return bool(owned) and set(owned).issubset(program.capability_dependencies)


_COST_FIELDS = frozenset(
    {
        "text",
        "mana",
        "complex_symbols",
        "tap_source",
        "untap_source",
        "discard_source",
        "sacrifice_source",
        "exile_source",
        "life_payment",
        "energy_payment",
        "loyalty_delta",
        "choices",
        "uncompiled_costs",
        "crew",
    }
)
_MANA_KEYS = frozenset({"GENERIC", "W", "U", "B", "R", "G", "C"})


def ordinary_saddle_node_capabilities(
    *, effects: Sequence[Mapping[str, Any]], target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str], cost_schema: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    if ({str(value).casefold() for value in mechanic_ids} != {"saddle"}
        or target_schema is not None or len(effects) != 1
        or dict(effects[0]) != {"op": SADDLE_OPERATION, "card": "$source.zone_object"}):
        return ()
    return (SADDLE_CAPABILITY,) if _fixed_power_tap_cost(cost_schema, "saddle") else ()


def ordinary_crew_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    cost_schema: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if mechanics != {CREW_MECHANIC_ID}:
        return ()
    if target_schema is not None or len(effects) != 1:
        return ()
    if dict(effects[0]) != {
        "op": "add_types_until_end_of_turn",
        "card": "$source.zone_object",
        "types": ["Artifact", "Creature"],
    }:
        return ()
    return (CREW_CAPABILITY_ID,) if _fixed_power_tap_cost(cost_schema, "crew") else ()


def _fixed_power_tap_cost(cost_schema: Mapping[str, Any] | None, kind: str) -> bool:
    fields = (_COST_FIELDS - {"crew"}) | {kind}
    if not isinstance(cost_schema, Mapping):
        return False
    actual = frozenset(cost_schema)
    valid_fields = (
        actual == fields
        or (kind == "crew" and actual == fields | {"activation_limit"} and cost_schema.get("activation_limit") == "once_per_turn")
        or (kind == "saddle" and actual == fields | {"source_counter_removal_cost"} and cost_schema["source_counter_removal_cost"] is None)
    )
    if not valid_fields:
        return False
    threshold = cost_schema.get(kind)
    if type(threshold) is not int or threshold < 0 or cost_schema.get("text") != f"{kind.title()} {threshold}":
        return False
    mana = cost_schema.get("mana")
    if (
        not isinstance(mana, Mapping)
        or frozenset(mana) != _MANA_KEYS
        or any(type(value) is not int or value != 0 for value in mana.values())
    ):
        return False
    if cost_schema.get("complex_symbols") != []:
        return False
    if any(
        cost_schema.get(field)
        for field in (
            "tap_source",
            "untap_source",
            "discard_source",
            "sacrifice_source",
            "exile_source",
            "life_payment",
            "energy_payment",
            "choices",
            "uncompiled_costs",
        )
    ):
        return False
    if cost_schema.get("loyalty_delta") is not None:
        return False
    return True


__all__ = ["ordinary_crew_node_capabilities", "ordinary_saddle_node_capabilities"]
