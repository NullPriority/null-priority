"""Closed conditional appendages on one already announced creature."""

from collections.abc import Mapping

from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison


FEROCIOUS_KEYWORD_CAPABILITY = "resolution.effect.ferocious_same_target_keywords"
FEROCIOUS_KEYWORD_TEMPLATE = "ferocious-same-target-keywords-v1"
SPELL_MASTERY_KEYWORD_TEMPLATE = "spell-mastery-controlled-creatures-keyword-v1"
_CHARACTERISTIC_MECHANICS = ("cr-611-continuous-effects", "cr-115-targets")
_CONTROLLED_CREATURES_PREDICATE = FrozenMap(
    ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller="$controller").to_dict()
)
_TARGET = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"],
})


def spell_mastery_condition():
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec

    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
        amount=2,
        quantity=CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=("graveyard",), token=False, types_any=("instant", "sorcery")),
            schema_version=2,
        ),
        schema_version=2,
    )


SUBTYPE_PUMP_CANTRIP_TEMPLATE = "same-target-subtype-pump-cantrip-v1"
SUBTYPE_PUMP_CANTRIP_CAPABILITY = "resolution.effect.same_target_subtype_pump_cantrip"
SUBTYPE_PUMP_CANTRIP_MECHANICS = (
    RESOLUTION_CONDITION_MECHANIC, *_CHARACTERISTIC_MECHANICS, "trample", "cr-121-drawing-a-card",
)
_SUBTYPE_PUMP = {"op": "modify_stats_until_end_of_turn", "card": "$target.0", "power": 1, "toughness": 0}
_CANTRIP = {"op": "draw", "player": "$controller", "count": 1, "private": True}


def subtype_pump_cantrip_target():
    return thaw_value(_TARGET)


def subtype_pump_cantrip_effects(subtype):
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec

    condition = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=1,
        quantity=CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE, schema_version=1,
            query=ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,)),
        ), schema_version=2,
    )
    return (
        _keyword("Trample"),
        {"op": RESOLUTION_CONDITION_OPERATION, "player": "$controller",
         "condition": condition.to_dict(), "effects": [dict(_SUBTYPE_PUMP)],
         "mechanic_ids": list(_CHARACTERISTIC_MECHANICS),
         "prefix_mechanic_ids": [*_CHARACTERISTIC_MECHANICS, "trample"]},
        dict(_CANTRIP),
    )


def uses_subtype_pump_cantrip(effects):
    return (len(effects) == 3 and effects[1].get("op") == RESOLUTION_CONDITION_OPERATION
            and FrozenMap(effects[0]) == FrozenMap(_keyword("Trample"))
            and FrozenMap(effects[2]) == FrozenMap(_CANTRIP))


def subtype_pump_cantrip_capabilities(effects, target_schema, mechanic_ids, cost_schema):
    from ..characteristic_fragments import characteristic_quantity_capabilities
    from ..creature_subtypes import canonical_creature_subtype
    from ..resolution_conditions import validate_resolution_condition_instruction

    if (not uses_subtype_pump_cantrip(effects) or FrozenMap(target_schema or {}) != _TARGET
            or set(SUBTYPE_PUMP_CANTRIP_MECHANICS) - set(mechanic_ids) or cost_schema is not None):
        return ()
    try:
        condition, _ = validate_resolution_condition_instruction(effects[1])
        subtypes = condition.quantity.query.subtypes_all if condition.quantity and condition.quantity.query else ()
        if len(subtypes) != 1 or canonical_creature_subtype(subtypes[0]) != subtypes[0]:
            return ()
        if tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, subtype_pump_cantrip_effects(subtypes[0]))):
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    if any(type(effects[1]["effects"][0][field]) is not int for field in ("power", "toughness")):
        return ()
    if type(effects[2]["count"]) is not int or effects[2]["private"] is not True:
        return ()
    return (SUBTYPE_PUMP_CANTRIP_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY,
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution",
            "combat.damage.assignment.trample", "zone.draw.library_to_hand",
            *characteristic_quantity_capabilities(condition.to_dict()))


def subtype_pump_cantrip_program_dependencies(program):
    if (SUBTYPE_PUMP_CANTRIP_CAPABILITY not in program.capability_dependencies
            and not uses_subtype_pump_cantrip(program.effects)):
        return ()
    required = subtype_pump_cantrip_capabilities(
        program.effects, program.target_schema, program.coverage, program.cost_schema,
    )
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.handlers):
        raise ValueError("Subtype pump cantrip requires its exact original spell, target, and ordered results")
    return required


def ferocious_creature_condition():
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
        predicate=ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",),
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, 4,
            ),
        ),
        schema_version=5,
    )


def _keyword(keyword):
    return {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": keyword}


def _spell_mastery_keyword_append_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    from ..characteristic_fragments import characteristic_quantity_capabilities

    required_mechanics = {RESOLUTION_CONDITION_MECHANIC, "cr-611-continuous-effects", "vigilance"}
    if (
        len(effects) != 2 or target_schema is not None or cost_schema is not None
        or not required_mechanics.issubset(mechanic_ids)
    ):
        return ()
    prefix, wrapper = effects
    if (
        not isinstance(prefix, Mapping)
        or prefix.get("op") != "modify_all_matching_permanents_until_end_of_turn"
        or set(prefix) != {"op", "predicate", "power", "toughness"}
        or FrozenMap(prefix["predicate"]) != _CONTROLLED_CREATURES_PREDICATE
        or type(prefix["power"]) is not int or type(prefix["toughness"]) is not int
    ):
        return ()
    condition = spell_mastery_condition().to_dict()
    expected_child = {
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": thaw_value(_CONTROLLED_CREATURES_PREDICATE),
        "power": 0, "toughness": 0, "keywords": ["Vigilance"],
    }
    expected_wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "player": "$controller",
        "condition": condition, "effects": [expected_child],
        "mechanic_ids": ["cr-611-continuous-effects", "vigilance"],
        "prefix_mechanic_ids": ["cr-611-continuous-effects"],
    }
    if FrozenMap(wrapper) != FrozenMap(expected_wrapper):
        return ()
    return (
        FEROCIOUS_KEYWORD_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY,
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "combat.attack.vigilance",
        *characteristic_quantity_capabilities(condition),
    )


def ferocious_keyword_append_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    spell_mastery = _spell_mastery_keyword_append_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids, cost_schema=cost_schema,
    )
    if spell_mastery:
        return spell_mastery
    required_mechanics = {
        RESOLUTION_CONDITION_MECHANIC, *_CHARACTERISTIC_MECHANICS,
        "double-strike", "trample",
    }
    if (len(effects) != 2 or FrozenMap(target_schema or {}) != _TARGET
            or not required_mechanics.issubset(mechanic_ids) or cost_schema is not None):
        return ()
    prefix, conditional = effects
    expected = {
        "op": RESOLUTION_CONDITION_OPERATION, "player": "$controller",
        "condition": ferocious_creature_condition().to_dict(), "effects": [_keyword("Trample")],
        "mechanic_ids": [*_CHARACTERISTIC_MECHANICS, "trample"],
        "prefix_mechanic_ids": [*_CHARACTERISTIC_MECHANICS, "double-strike"],
    }
    if FrozenMap(prefix) != FrozenMap(_keyword("Double Strike")) or FrozenMap(conditional) != FrozenMap(expected):
        return ()
    return (
        FEROCIOUS_KEYWORD_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY, "condition.creature.fixed_numeric_exists",
        "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution",
        "combat.damage.participation.strike_steps", "combat.damage.assignment.trample",
    )


def _uses_spell_mastery_keyword_append(effects):
    if len(effects) != 2:
        return False
    prefix, wrapper = effects
    if (
        not isinstance(prefix, Mapping)
        or prefix.get("op") != "modify_all_matching_permanents_until_end_of_turn"
        or not isinstance(wrapper, Mapping)
        or wrapper.get("op") != RESOLUTION_CONDITION_OPERATION
        or "schema_version" in wrapper
    ):
        return False
    children = wrapper.get("effects")
    return (
        isinstance(children, (list, tuple)) and len(children) == 1
        and isinstance(children[0], Mapping)
        and children[0].get("op") == "modify_all_matching_permanents_until_end_of_turn"
        and children[0].get("keywords") == ["Vigilance"]
    )


def uses_ferocious_keyword_append(effects):
    if _uses_spell_mastery_keyword_append(effects):
        return True
    if len(effects) != 2 or FrozenMap(effects[0]) != FrozenMap(_keyword("Double Strike")):
        return False
    wrapper = effects[1]
    children = wrapper.get("effects")
    return (
        wrapper.get("op") == RESOLUTION_CONDITION_OPERATION and "schema_version" not in wrapper
        and isinstance(children, (list, tuple))
        and len(children) == 1 and isinstance(children[0], Mapping)
        and FrozenMap(children[0]) == FrozenMap(_keyword("Trample"))
    )


def ferocious_keyword_append_program_dependencies(program):
    template_id = program.provenance.get("template_id")
    marked = (FEROCIOUS_KEYWORD_CAPABILITY in program.capability_dependencies
              or template_id in (FEROCIOUS_KEYWORD_TEMPLATE, SPELL_MASTERY_KEYWORD_TEMPLATE))
    if not marked and not uses_ferocious_keyword_append(program.effects):
        return ()
    capabilities = ferocious_keyword_append_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        cost_schema=program.cost_schema,
    )
    if (not capabilities or (program.event, program.active_zone) != ("resolve", "stack")
            or template_id not in (FEROCIOUS_KEYWORD_TEMPLATE, SPELL_MASTERY_KEYWORD_TEMPLATE)
            or program.event_condition is not None or program.handlers):
        raise ValueError("Ferocious keyword continuation requires the original resolving spell")
    return capabilities
