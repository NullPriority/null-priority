from __future__ import annotations

"""Strict v2 selection/result capability binding beside the existing owner."""

from importlib import import_module
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap

from ..attachment_references import ATTACHMENT_INFORMATION_CAPABILITY, AttachmentReferenceSpec
from ..object_predicate import ObjectQuerySpec, object_query_capabilities
from ..next_turn_effect import NEXT_TURN_EFFECT_CAPABILITY, NEXT_TURN_EFFECT_FIELD, next_turn_effect_dependencies
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..source_tap_effect import source_tap_effect_dependencies
from ..basic_type_setting_model import BASIC_TYPE_SETTING_CAPABILITY
from ..target_land_type_model import (
    FIXED_TARGET_LAND_TYPE_CAPABILITY, FIXED_TARGET_LAND_TYPE_MECHANIC, FixedTargetLandTypeSpec,
    SOURCE_PRESENT_LAND_TYPE_CAPABILITY, NEXT_UNTAP_LAND_TYPE_CAPABILITY, SOURCE_EXIT_LAND_TYPE_CAPABILITY,
)
from ..zone_object_subtype_grants import LOCKED_CREATURE_SUBTYPE_CAPABILITY
from ..resolution_characteristic_model import (
    CountedTargetLandAnimationSpec, COUNTED_TARGET_LAND_ANIMATION_CAPABILITY, COUNTED_TARGET_LAND_ANIMATION_VERSION,
    GATE_COUNT_LAND_ANIMATION_CAPABILITY,
    CHARACTERISTIC_OPERATION, FIXED_TARGET_COLOR_CAPABILITY, FIXED_TARGET_COLOR_MECHANIC,
    FIXED_TARGET_COLOR_VERSION, decode_fixed_target_color, fixed_target_color_schema,
    DERIVED_CHARACTERISTIC_CAPABILITY, RECIPIENT_MANA_VALUE, DerivedResolutionCharacteristicsSpec,
    IndefiniteSourceAnimationSpec, INDEFINITE_SOURCE_ANIMATION_CAPABILITY, INDEFINITE_SOURCE_ANIMATION_MECHANIC,
    IndefiniteEnchantmentFormSpec, INDEFINITE_ENCHANTMENT_FORM_CAPABILITY, INDEFINITE_ENCHANTMENT_FORM_MECHANIC,
    PERMANENT_CHARACTERISTIC_CAPABILITY, PERMANENT_CHARACTERISTIC_MECHANIC, FixedResolutionSubtypeGrantSpec,
    FIXED_SUBTYPE_BASE_CAPABILITY,
    FixedResolutionModifierSpec, FixedResolutionSubtypeSettingSpec, decode_temporary_creature_type_choice,
    FixedResolutionCardTypeAdditionSpec, TARGET_CARD_TYPE_ADDITION_CAPABILITY, TARGET_CARD_TYPE_ADDITION_MECHANIC,
    IndefiniteTargetLandAnimationSpec, INDEFINITE_TARGET_LAND_ANIMATION_CAPABILITY, INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC,
    ColoredLandAnimationSpec, ZeroBasePowerSpec,
    fixed_resolution_characteristic_instruction, TargetPlayerCreatureOverwriteSpec,
    target_player_creature_overwrite_schema, TargetCreatureAbilityLossSpec,
    ALL_CREATURE_ABILITY_LOSS_VERSION, TARGET_CREATURE_ABILITY_LOSS_VERSION, target_creature_ability_loss_schema,
    NEXT_TURN_TARGET_LAND_ANIMATION_VERSION, NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY,
    NEXT_TURN_TARGET_LAND_ANIMATION_MECHANIC, NEXT_TURN_TARGET_LAND_ANIMATION_MECHANICS,
    next_turn_target_land_animation_schema,
)
from ..compiler.fixed_resolution_characteristic_queries import fixed_resolution_characteristic_query_is_closed
from .creature_subtype_set_results import (
    CREATURE_SUBTYPE_SET_RESULT_CAPABILITY, CREATURE_SUBTYPE_SET_RESULT_MECHANIC,
    PAID_CONTROLLER_SUBTYPE_SET_CAPABILITY,
    creature_subtype_set_node_capabilities, is_creature_subtype_set_result,
)


_CONTINUOUS_EFFECT_MECHANIC_OWNERS = frozenset({
    "continuous.power_toughness.fixed_anthem",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "continuous.resolution.declaration_rules_until_end_of_turn",
    "combat.declaration.source_block_pair",
    "continuous.resolution.fixed_keyword_zone_object",
    LOCKED_CREATURE_SUBTYPE_CAPABILITY,
    INDEFINITE_SOURCE_ANIMATION_CAPABILITY,
    INDEFINITE_ENCHANTMENT_FORM_CAPABILITY,
    FIXED_TARGET_COLOR_CAPABILITY,
    TARGET_CARD_TYPE_ADDITION_CAPABILITY,
    INDEFINITE_TARGET_LAND_ANIMATION_CAPABILITY,
    NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY,
})


def continuous_resolution_covered_mechanics(supplied: set[str]) -> set[str]:
    covered = {"cr-611-continuous-effects"} if supplied.intersection(_CONTINUOUS_EFFECT_MECHANIC_OWNERS) else set()
    if INDEFINITE_SOURCE_ANIMATION_CAPABILITY in supplied:
        covered.add(INDEFINITE_SOURCE_ANIMATION_MECHANIC)
    if INDEFINITE_ENCHANTMENT_FORM_CAPABILITY in supplied:
        covered.add(INDEFINITE_ENCHANTMENT_FORM_MECHANIC)
    if TARGET_CARD_TYPE_ADDITION_CAPABILITY in supplied:
        covered.add(TARGET_CARD_TYPE_ADDITION_MECHANIC)
    if INDEFINITE_TARGET_LAND_ANIMATION_CAPABILITY in supplied:
        covered.add(INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC)
    if NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY in supplied:
        covered.add(NEXT_TURN_TARGET_LAND_ANIMATION_MECHANIC)
    if {CREATURE_SUBTYPE_SET_RESULT_CAPABILITY, PAID_CONTROLLER_SUBTYPE_SET_CAPABILITY} & supplied:
        covered.update((CREATURE_SUBTYPE_SET_RESULT_MECHANIC, "cr-611-continuous-effects"))
    if FIXED_TARGET_LAND_TYPE_CAPABILITY in supplied:
        covered.update((FIXED_TARGET_LAND_TYPE_MECHANIC, "cr-611-continuous-effects"))
    return covered


def fixed_target_color_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (len(effects) == 1 and effects[0].get("op") == "choose_option"
            and effects[0].get("prompt") == "Choose a color for the target."):
        from .resolution_colors import target_color_choice_capabilities

        return target_color_choice_capabilities(effects[0], target_schema, mechanic_ids)
    from ..resolution_color_model import TARGET_COLOR_VERSIONS
    if any(e.get('schema_version') in TARGET_COLOR_VERSIONS for e in effects):
        from .resolution_colors import resolution_color_node_capabilities
        return resolution_color_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if (len(effects) != 1 or target_schema != fixed_target_color_schema()
            or not {FIXED_TARGET_COLOR_MECHANIC, "cr-611-continuous-effects", "cr-115-targets"} <= set(mechanic_ids)):
        return ()
    try:
        decode_fixed_target_color(effects[0])
    except (TypeError, ValueError):
        return ()
    return (FIXED_TARGET_COLOR_CAPABILITY, "target.revalidate_resolution")


def fixed_target_color_runtime_dependencies(program):
    from .resolution_colors import resolution_color_runtime_dependencies
    required = set(resolution_color_runtime_dependencies(program))

    def visit(value):
        if isinstance(value, Mapping):
            if value.get("op") == CHARACTERISTIC_OPERATION and value.get("schema_version") == FIXED_TARGET_COLOR_VERSION:
                owners = fixed_target_color_node_capabilities(effects=(value,), target_schema=program.target_schema,
                    mechanic_ids=(FIXED_TARGET_COLOR_MECHANIC, "cr-611-continuous-effects", "cr-115-targets"))
                if not owners:
                    raise ValueError("Fixed target color lacks complete target and layer authority")
                required.update(owners)
                return
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)

    visit(program.effects)
    return tuple(sorted(required))


def fixed_resolution_characteristic_set_is_closed(query: ObjectQuerySpec) -> bool:
    from dataclasses import replace
    symbolic=replace(query,controller='$controller' if query.controller is not None else None,
                     excluded_controllers=('$controller',) if query.excluded_controllers else ())
    return not query.keywords_none and fixed_resolution_characteristic_query_is_closed(symbolic,target_schema=None)


def temporary_creature_type_node_capabilities(*, effects, target_schema, mechanic_ids):
    if len(effects) != 1 or "cr-611-continuous-effects" not in mechanic_ids:
        return ()
    try:
        selection, _excluded = decode_temporary_creature_type_choice(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    required = {PERMANENT_CHARACTERISTIC_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn"}
    if selection == "$target.0":
        from .permanent_predicate_capability_shapes import direct_permanent_target_schema_is_closed, direct_target_predicate_capabilities

        if ("cr-115-targets" not in mechanic_ids or not direct_permanent_target_schema_is_closed(target_schema)
                or (target_schema.get("types_any") != ["creature"] and "creature" not in target_schema.get("types_all", ()))):
            return ()
        required.update(("target.revalidate_resolution", *direct_target_predicate_capabilities(target_schema)))
    elif target_schema is not None:
        return ()
    elif isinstance(selection, ObjectQuerySpec):
        required.update(object_query_capabilities(selection))
    elif isinstance(selection, AttachmentReferenceSpec):
        required.add(ATTACHMENT_INFORMATION_CAPABILITY)
    return tuple(sorted(required))


def temporary_creature_type_runtime_dependencies(program):
    effects = program.effects
    chosen = [effect for effect in effects if effect.get("op") == "choose_creature_type" and "schema_version" in effect]
    if not chosen:
        return ()
    required = temporary_creature_type_node_capabilities(
        effects=effects, target_schema=program.target_schema,
        mechanic_ids=("cr-611-continuous-effects", "cr-115-targets"),
    )
    if not required:
        raise ValueError("A temporary creature type choice requires its complete subject and layer owners")
    return required


def is_target_creature_ability_loss(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == CHARACTERISTIC_OPERATION
            and effect.get("schema_version") == TARGET_CREATURE_ABILITY_LOSS_VERSION)


def targeted_tap_then_ability_loss_capabilities(*, effects, target_schema, mechanic_ids):
    from .tap_state_capability_shapes import targeted_tap_state_node_capabilities

    if (len(effects) != 2 or effects[0] != {"op": "tap", "card": "$target.0"}
            or target_schema != target_creature_ability_loss_schema()
            or not {"cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC} <= set(mechanic_ids)):
        return ()
    try:
        spec, card = fixed_resolution_characteristic_instruction(effects[1])
    except (ValueError, TypeError, KeyError):
        return ()
    if not isinstance(spec, TargetCreatureAbilityLossSpec) or card != "$target.0":
        return ()
    tap = targeted_tap_state_node_capabilities(
        effects=(effects[0],), target_schema=target_schema, mechanic_ids=mechanic_ids,
    )
    return (*tap, PERMANENT_CHARACTERISTIC_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn") if tap else ()


NEXT_TURN_ARTIFACT_ANIMATION_CAPABILITY = "continuous.resolution.optional_artifact_mana_value_next_turn"


def next_turn_artifact_animation_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "up_to": 1,
            "types_any": ["artifact"], "types_none": ["creature"]}


def is_next_turn_artifact_animation(effect):
    from ..resolution_characteristic_model import DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION

    return (isinstance(effect, Mapping) and effect.get("op") == CHARACTERISTIC_OPERATION
            and effect.get("schema_version") == DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION
            and NEXT_TURN_EFFECT_FIELD in effect)


def next_turn_artifact_animation_activation_capabilities(*, effects, target_schema, mechanic_ids, active_zone, cost_schema):
    from .silver_exile_loyalty import _closed_loyalty_price

    if (len(effects) != 1 or not is_next_turn_artifact_animation(effects[0])
            or active_zone != "battlefield" or not _closed_loyalty_price(cost_schema, 1)):
        return ()
    return fixed_resolution_characteristic_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
    )


def is_next_turn_target_land_animation(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == CHARACTERISTIC_OPERATION
            and effect.get("schema_version") == NEXT_TURN_TARGET_LAND_ANIMATION_VERSION)


def targeted_untap_then_animate_land_capabilities(*, effects, target_schema, mechanic_ids):
    from .tap_state_capability_shapes import targeted_tap_state_node_capabilities

    if (len(effects) != 2 or effects[0] != {"op": "untap", "card": "$target.0"}
            or not is_next_turn_target_land_animation(effects[1])
            or target_schema != next_turn_target_land_animation_schema()
            or type(target_schema.get("count")) is not int
            or not set(NEXT_TURN_TARGET_LAND_ANIMATION_MECHANICS) <= set(mechanic_ids)):
        return ()
    try:
        settings, _card = fixed_resolution_characteristic_instruction(effects[1])
    except (TypeError, ValueError, KeyError):
        return ()
    tap = targeted_tap_state_node_capabilities(
        effects=effects[:1], target_schema=target_schema, mechanic_ids=mechanic_ids,
    )
    if not tap:
        return ()
    return (*tap, NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY, PERMANENT_CHARACTERISTIC_CAPABILITY,
            "continuous.resolution.fixed_characteristics_until_end_of_turn", NEXT_TURN_EFFECT_CAPABILITY,
            *(cap for keyword in settings.keywords for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]))


def next_turn_land_animation_activation_capabilities(*, effects, target_schema, mechanic_ids, active_zone, cost_schema):
    loyalty = (cost_schema or {}).get("loyalty_delta")
    if active_zone != "battlefield" or type(loyalty) is not int or loyalty != 1 or cost_schema.get("text") != "+1":
        return ()
    return targeted_untap_then_animate_land_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
    )


def _fixed_target_land_type_dependencies(
    effects: Any, target_schema: Any, mechanics: set[str],
) -> tuple[str, ...]:
    if (len(effects) != 1 or not {"cr-611-continuous-effects", "cr-115-targets"} <= mechanics
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int):
        return ()
    try:
        spec, selection = fixed_resolution_characteristic_instruction(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    if (not isinstance(spec, FixedTargetLandTypeSpec) or selection != "$target.0"
            or FrozenMap(spec.target_schema()) != FrozenMap(target_schema)):
        return ()
    required = (FIXED_TARGET_LAND_TYPE_CAPABILITY, BASIC_TYPE_SETTING_CAPABILITY,
                "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution")
    if spec.duration == "until_source_leaves":
        return (*required, SOURCE_PRESENT_LAND_TYPE_CAPABILITY)
    if spec.duration == "until_recipient_controller_untap":
        return (*required, NEXT_UNTAP_LAND_TYPE_CAPABILITY)
    if spec.duration == "until_source_battlefield_exit":
        return (*required, SOURCE_EXIT_LAND_TYPE_CAPABILITY)
    return required


def _derived_characteristic_capabilities(
    spec: DerivedResolutionCharacteristicsSpec,
    selection: str | ObjectQuerySpec,
    effect: Mapping[str, Any],
    target_schema: Any,
    mechanics: set[str],
    dependencies: set[str],
) -> tuple[str, ...]:
    from ..compiler.direct_target import DirectPermanentTargetSpec
    from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY

    if spec.is_base_only:
        if target_schema is not None:
            return ()
        return tuple(sorted({
            *dependencies, DERIVED_CHARACTERISTIC_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
            *object_query_capabilities(selection),
        }))
    if selection == "$source.zone_object" and target_schema is None:
        if spec.quantity == "greatest_owned_commander_mana_value":
            from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
            return tuple(sorted({*dependencies, DERIVED_CHARACTERISTIC_CAPABILITY,
                                 "continuous.resolution.commander_max_animation",
                                 *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Reach"]})) if "reach" in mechanics else ()
        return tuple(sorted({*dependencies, DERIVED_CHARACTERISTIC_CAPABILITY, DECLARED_AMOUNT_CAPABILITY}))
    if selection != "$target.0" or "cr-115-targets" not in mechanics:
        return ()
    if is_next_turn_artifact_animation(effect):
        if (spec.quantity != RECIPIENT_MANA_VALUE or not isinstance(target_schema, Mapping)
                or type(target_schema.get("up_to")) is not int or target_schema != next_turn_artifact_animation_schema()):
            return ()
        return tuple(sorted({*dependencies, DERIVED_CHARACTERISTIC_CAPABILITY,
                             NEXT_TURN_ARTIFACT_ANIMATION_CAPABILITY, "target.revalidate_resolution"}))
    if spec.quantity == RECIPIENT_MANA_VALUE:
        expected = DirectPermanentTargetSpec(types_any=("artifact",), types_none=("creature",))
    else:
        expected = DirectPermanentTargetSpec(types_any=("creature",))
        dependencies = {*dependencies, DECLARED_AMOUNT_CAPABILITY}
    if target_schema != expected.to_target_schema():
        return ()
    return tuple(sorted({*dependencies, DERIVED_CHARACTERISTIC_CAPABILITY, "target.revalidate_resolution"}))


def _zero_base_power_capabilities(selection, target_schema, mechanics, dependencies):
    from ..compiler.direct_target import direct_permanent_target_spec
    from .node_capability_shapes import direct_target_predicate_capabilities

    if (selection != "$target.0" or "cr-115-targets" not in mechanics
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or not any(target_schema == target.to_target_schema()
                       for term in ("target attacking creature", "target creature with flying")
                       if (target := direct_permanent_target_spec(term)) is not None)):
        return ()
    return tuple(sorted({*dependencies, "target.revalidate_resolution",
                         *direct_target_predicate_capabilities(target_schema)}))


_CORE_CHARACTERISTIC_MECHANICS = frozenset({
    PERMANENT_CHARACTERISTIC_MECHANIC, INDEFINITE_SOURCE_ANIMATION_MECHANIC,
    INDEFINITE_ENCHANTMENT_FORM_MECHANIC, TARGET_CARD_TYPE_ADDITION_MECHANIC,
    INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC,
})
_ALL_CREATURES_QUERY = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
_INDEF_OWNED_LAND_SCHEMA = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["land"], "controller_relation": "you"}


def _granted_land_animation_capabilities(effects, target_schema, mechanics):
    mod = import_module(".granted_land_animation", __package__)
    if (len(effects) != 1 or target_schema is None or FrozenMap(target_schema) != FrozenMap(mod.animation_target_schema())
            or not {mod.MECHANIC, "cr-115-targets", "cr-611-continuous-effects"} <= mechanics):
        return ()
    try:
        spec, _sel = fixed_resolution_characteristic_instruction(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return spec.capability_dependencies


_EARLY_CHARACTERISTIC_ROUTES = (
    (lambda e, _m: any(import_module(".granted_land_animation", __package__).uses_granted_land_animation(x) for x in e), _granted_land_animation_capabilities),
    (lambda e, _m: any(is_next_turn_target_land_animation(x) for x in e), lambda e, ts, m: targeted_untap_then_animate_land_capabilities(effects=e, target_schema=ts, mechanic_ids=m)),
    (lambda e, _m: any(is_target_creature_ability_loss(x) for x in e), lambda e, ts, m: targeted_tap_then_ability_loss_capabilities(effects=e, target_schema=ts, mechanic_ids=m)),
    (lambda e, _m: any(import_module(".source_block_defender", __package__).is_source_block_defender_instruction(x) for x in e),
     lambda e, ts, m: import_module(".source_block_defender", __package__).source_block_defender_node_capabilities(effects=e, target_schema=ts, mechanics=m)),
    (lambda e, _m: any(is_creature_subtype_set_result(x) for x in e), lambda e, ts, m: creature_subtype_set_node_capabilities(effects=e, target_schema=ts, mechanics=m)),
    (lambda _e, m: FIXED_TARGET_LAND_TYPE_MECHANIC in m, _fixed_target_land_type_dependencies),
)


def _card_type_addition_caps(spec, selection, target_schema, mechanics):
    from .permanent_predicate_capability_shapes import direct_permanent_target_schema_is_closed, direct_target_predicate_capabilities
    if (not {TARGET_CARD_TYPE_ADDITION_MECHANIC, "cr-115-targets"} <= mechanics
            or selection != "$target.0" or not direct_permanent_target_schema_is_closed(target_schema)):
        return ()
    if spec.added_color is not None:
        from ..compiler.direct_target import direct_permanent_target_spec
        if (target_schema != direct_permanent_target_spec("target creature you control").to_target_schema()
                or type(target_schema.get("count")) is not int):
            return ()
    if ((spec.power or spec.toughness) and target_schema.get("types_any") != ["creature"]
            and "creature" not in target_schema.get("types_all", ())):
        return ()
    return (*spec.capability_dependencies, *direct_target_predicate_capabilities(target_schema))


_PRE_PERMANENT_SPEC_ROUTES = (
    (ColoredLandAnimationSpec, lambda spec, sel, ts, m: spec.capability_dependencies if (
        sel == "$target.0" and isinstance(ts, Mapping) and type(ts.get("count")) is int
        and ts == spec.target_schema() and {INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC, "cr-115-targets"} <= m) else ()),
    (IndefiniteTargetLandAnimationSpec, lambda spec, sel, ts, m: spec.capability_dependencies if (
        sel == "$target.0" and ts == _INDEF_OWNED_LAND_SCHEMA and {INDEFINITE_TARGET_LAND_ANIMATION_MECHANIC, "cr-115-targets"} <= m) else ()),
    (FixedResolutionCardTypeAdditionSpec, _card_type_addition_caps),
    (IndefiniteEnchantmentFormSpec, lambda spec, _s, ts, m: spec.capability_dependencies if ts is None and INDEFINITE_ENCHANTMENT_FORM_MECHANIC in m else ()),
    (IndefiniteSourceAnimationSpec, lambda spec, _s, ts, m: spec.capability_dependencies if ts is None and INDEFINITE_SOURCE_ANIMATION_MECHANIC in m else ()),
)


def _counted_land_animation_caps(spec, selection, _effect, target_schema, mechanics, deps):
    from ..compiler.direct_target import direct_permanent_target_spec
    if (selection != "$target.0" or target_schema != direct_permanent_target_spec("target land you control").to_target_schema()
            or not {"cr-115-targets", *(k.casefold() for k in spec.keywords)} <= mechanics):
        return ()
    return tuple(sorted({
        *deps, GATE_COUNT_LAND_ANIMATION_CAPABILITY if spec.gates else COUNTED_TARGET_LAND_ANIMATION_CAPABILITY,
        "target.revalidate_resolution", *spec.quantity.capability_dependencies,
        *(cap for kw in spec.keywords for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[kw]),
    }))


_PERMANENT_SPEC_ROUTES = (
    (TargetPlayerCreatureOverwriteSpec, lambda _s, _sel, _e, ts, m, deps: tuple(sorted({*deps, "target.revalidate_resolution"}))
        if ts == target_player_creature_overwrite_schema() and "cr-115-targets" in m else ()),
    (CountedTargetLandAnimationSpec, _counted_land_animation_caps),
    (DerivedResolutionCharacteristicsSpec, _derived_characteristic_capabilities),
    (FixedResolutionModifierSpec, lambda _s, sel, _e, ts, _m, deps: tuple(sorted(deps)) if ts is None and sel == _ALL_CREATURES_QUERY else ()),
    (ZeroBasePowerSpec, lambda _s, sel, _e, ts, m, deps: _zero_base_power_capabilities(sel, ts, m, deps)),
)


def _subtype_grant_capabilities(spec, selection, target_schema, mechanics, dependencies):
    from ..resolution_characteristic_model import AVATAR_KEYWORD_GRANT_VERSION
    if spec.schema_version == AVATAR_KEYWORD_GRANT_VERSION:
        from ..compiler.direct_target import direct_permanent_target_spec
        if (target_schema != direct_permanent_target_spec("target creature you control").to_target_schema()
                or type(target_schema.get("count")) is not int):
            return ()
    if spec.base_power_toughness is not None:
        return () if (target_schema is not None or not isinstance(selection, ObjectQuerySpec)) else tuple(
            sorted({*dependencies, FIXED_SUBTYPE_BASE_CAPABILITY, *object_query_capabilities(selection)}))
    from .permanent_predicate_capability_shapes import direct_permanent_target_schema_is_closed, direct_target_predicate_capabilities
    if (selection != "$target.0" or not direct_permanent_target_schema_is_closed(target_schema)
            or "cr-115-targets" not in mechanics
            or (target_schema.get("types_any") != ["creature"] and "creature" not in target_schema.get("types_all", ()))):
        return ()
    return tuple(sorted({*dependencies, "target.revalidate_resolution", *direct_target_predicate_capabilities(target_schema)}))


def _default_characteristic_capabilities(spec, selection, target_schema, mechanics, dependencies):
    if isinstance(selection, ObjectQuerySpec):
        if selection.keywords_none or not fixed_resolution_characteristic_query_is_closed(selection, target_schema=target_schema):
            return ()
        if spec.card_types is None and "creature" not in selection.types_all:
            return ()
    elif selection == "$source.zone_object":
        if target_schema is not None:
            return ()
    elif selection == "$target.0":
        from .node_capability_shapes import direct_target_predicate_capabilities
        if (not isinstance(target_schema, Mapping) or target_schema.get("count") != 1
                or target_schema.get("zones") != ["battlefield"] or target_schema.get("categories") != ["permanent"]
                or (spec.card_types is None and target_schema.get("types_any") != ["creature"])):
            return ()
        dependencies.update(direct_target_predicate_capabilities(target_schema))
    else:
        return ()
    if target_schema is not None:
        if "cr-115-targets" not in mechanics:
            return ()
        dependencies.add("target.revalidate_resolution")
    return tuple(sorted(dependencies))


def fixed_resolution_characteristic_capabilities(*, effects: Any, target_schema: Any, mechanic_ids: Any) -> tuple[str, ...]:
    from ..resolution_characteristic_model import INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION
    if any(effect.get("schema_version") == INDEFINITE_TARGET_SUBTYPE_KEYWORD_VERSION for effect in effects):
        return ()
    mechanics = set(mechanic_ids)
    for matches, handler in _EARLY_CHARACTERISTIC_ROUTES:
        if matches(effects, mechanics):
            return handler(effects, target_schema, mechanics)
    if "cr-611-continuous-effects" not in mechanics or len(effects) != 1 or not mechanics.intersection(_CORE_CHARACTERISTIC_MECHANICS):
        return ()
    try:
        spec, selection = fixed_resolution_characteristic_instruction(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    for spec_type, handler in _PRE_PERMANENT_SPEC_ROUTES:
        if isinstance(spec, spec_type):
            return handler(spec, selection, target_schema, mechanics)
    if PERMANENT_CHARACTERISTIC_MECHANIC not in mechanics or isinstance(spec, FixedResolutionSubtypeSettingSpec):
        return ()
    dependencies = {PERMANENT_CHARACTERISTIC_CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    *next_turn_effect_dependencies(effects[0]), *source_tap_effect_dependencies(effects[0])}
    if effects[0].get("schema_version") == ALL_CREATURE_ABILITY_LOSS_VERSION:
        return () if (target_schema is not None or not isinstance(selection, ObjectQuerySpec)) else tuple(
            sorted({*dependencies, *object_query_capabilities(selection)}))
    for spec_type, handler in _PERMANENT_SPEC_ROUTES:
        if isinstance(spec, spec_type):
            return handler(spec, selection, effects[0], target_schema, mechanics, dependencies)
    if not {keyword.casefold() for keyword in spec.keywords} <= mechanics:
        return ()
    if isinstance(spec, FixedResolutionSubtypeGrantSpec):
        return _subtype_grant_capabilities(spec, selection, target_schema, mechanics, dependencies)
    return _default_characteristic_capabilities(spec, selection, target_schema, mechanics, dependencies)


def counted_land_animation_runtime_dependencies(program) -> tuple[str, ...]:
    from .effect_shape_walkers import nested_effects

    if not any(effect.get("op") == CHARACTERISTIC_OPERATION
               and effect.get("schema_version") == COUNTED_TARGET_LAND_ANIMATION_VERSION
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..replacement.immutable import FrozenMap
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    owners = fixed_resolution_characteristic_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    abilities = activated_abilities_from_descriptors(program.handlers)
    gates = GATE_COUNT_LAND_ANIMATION_CAPABILITY in owners
    if gates:
        from ..compiler.activated_costs import plain_tap_activation_price_is_closed

        if not plain_tap_activation_price_is_closed(program.cost_schema):
            raise ValueError("Gate animation requires exactly the original source tap")
    if ((not gates and COUNTED_TARGET_LAND_ANIMATION_CAPABILITY not in owners)
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or len(program.handlers) != 1 or len(abilities) != 1):
        raise ValueError("Counted land animation requires the exact ordinary battlefield activation")
    ability, = abilities
    if (ability.builtin_semantic_key != program.key or program.ability_id != f"ability:{ability.ability_id}"
            or ability.mana_ability or ability.tap_source is not gates or ability.sorcery_speed is not gates
            or ability.uncompiled_costs
            or ability.activation_conditions or ability.generic_reduction_per_legendary_creature
            or ability.zones != ("battlefield",) or ability.cost_text != ("{T}" if gates else "{3}{G}")
            or ability.target_schema != FrozenMap(program.target_schema)
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema or {})):
        raise ValueError("Counted land animation lost the original target or activation price")
    return owners


def validate_derived_characteristic_program(program) -> tuple[str, ...]:
    owners = fixed_resolution_characteristic_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if DERIVED_CHARACTERISTIC_CAPABILITY not in owners:
        raise ValueError("Derived base stats require a complete characteristic effect and its exact recipients")
    if NEXT_TURN_ARTIFACT_ANIMATION_CAPABILITY in owners:
        from ..replacement.immutable import thaw_value
        from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        if (not next_turn_artifact_animation_activation_capabilities(
                effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
                active_zone=program.active_zone, cost_schema=program.cost_schema)
                or program.event != "activate" or len(program.handlers) != 1 or program.event_condition is not None):
            raise ValueError("Next-turn artifact animation needs its original +1 battlefield loyalty ability")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if (ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != 1
                or thaw_value(ability.target_schema) != thaw_value(program.target_schema)):
            raise ValueError("Next-turn artifact animation lost its catalog or optional target")
    spec, _selection = fixed_resolution_characteristic_instruction(program.effects[0])
    if _selection == "$source.zone_object":
        from ..compiler.activated_costs import activated_ability_cost
        from ..replacement.immutable import FrozenMap
        from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

        abilities = activated_abilities_from_descriptors(program.handlers)
        if ((program.event, program.active_zone) != ("activate", "battlefield")
                or program.target_schema is not None or program.event_condition is not None
                or len(program.handlers) != 1 or len(abilities) != 1):
            raise ValueError("Derived land form requires one untargeted battlefield activation")
        ability, = abilities
        commander = spec.quantity == "greatest_owned_commander_mana_value"
        if (ability.builtin_semantic_key != program.key or program.ability_id != f"ability:{ability.ability_id}"
                or ability.mana_ability or ability.tap_source or ability.sorcery_speed or ability.uncompiled_costs
                or ability.activation_conditions or ability.generic_reduction_per_legendary_creature
                or ability.zones != ("battlefield",) or ability.target_schema is not None
                or ability.cost_text != ("{3}" if commander else "{X}{G}")
                or ability.announced_x_minimum != (0 if commander else 1)
                or ability.announced_x_symbols != (None if commander else 1)
                or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema or {})):
            raise ValueError("Derived land form lost its original activation or mana price")
        if not commander:
            from .announced_ability_copies import program_dependencies
            program_dependencies(program)
        return owners
    if spec.is_base_only and (
        program.active_zone != "stack" or program.handlers or program.event_condition is not None
        or program.cost_schema is not None
    ):
        raise ValueError("Base-only X requires the original untargeted spell resolution")
    if spec.quantity != RECIPIENT_MANA_VALUE and (program.event != "resolve" or not program.ability_id.startswith("spell:")):
        raise ValueError("Announced X for base stats requires its spell's cast")
    return owners
