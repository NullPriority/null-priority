from __future__ import annotations

"""Typed executable abilities for represented predefined-token profiles."""

from dataclasses import replace
from enum import Enum
from typing import Any, Mapping

from .abilities import ActivatedAbility, CostChoice
from .object_predicate import ObjectQuerySpec
from .fixed_mana_abilities import FixedManaMode
from .fixed_mana_results import FixedManaResultSpec, GAIN_CONTROLLER_LIFE
from .fixed_token_production import (
    BLOOD_TOKEN_CHARACTERISTICS, FOOD_TOKEN_CHARACTERISTICS,
    CLUE_TOKEN_CHARACTERISTICS, SHARD_TOKEN_CHARACTERISTICS, SHARD_RESOLUTION_KEY,
    GOLD_TOKEN_MANA_ABILITY, GOLD_TOKEN_MANA_PROFILE, TOKEN_MANA_LIFE_ABILITY, TOKEN_MANA_LIFE_PROFILE,
    TAP_ANY_COLOR_TOKEN_MANA_ABILITY, TAP_ANY_COLOR_TOKEN_MANA_PROFILE,
    NAMED_THREE_MANA_TOKEN_ABILITY, NAMED_THREE_MANA_TOKEN_PROFILE,
)
from .replacement.immutable import FrozenMap
from .util import normalize_mana_bundle
from .defined_token_faces import (
    DEFINED_TOKEN_FACES_FIELD, DEFINED_TOKEN_ACTIVE_FACE_FIELD, DEFINED_TOKEN_TRANSFORM_KEY,
    DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD, INCUBATOR_TRANSFORM_PROFILE,
    DEFINED_TOKEN_UNIFORM_COPY_FIELD, validate_uniform_copy_values,
    DefinedTransformingToken,
)


class StandardTokenAbilityProfile(str, Enum):
    TWO_TRANSFORM_SOURCE = INCUBATOR_TRANSFORM_PROFILE
    TAP_RED_GREEN_MANA = "tap_red_or_green_mana_v1"
    TAP_SAC_ANY_COLOR_MANA = "tap_sac_any_color_mana_v1"
    TAP_SAC_THREE_OF_ONE_COLOR = NAMED_THREE_MANA_TOKEN_PROFILE
    TAP_ANY_COLOR_MANA = TAP_ANY_COLOR_TOKEN_MANA_PROFILE
    SAC_ANY_COLOR_MANA = GOLD_TOKEN_MANA_PROFILE
    SAC_COLORLESS_MANA = "sac_colorless_mana_v1"
    TAP_SAC_MANA_LIFE = TOKEN_MANA_LIFE_PROFILE
    TWO_TAP_SAC_GAIN_THREE_LIFE = FOOD_TOKEN_CHARACTERISTICS["activated_ability_profile"]
    TWO_SAC_DRAW_CARD = CLUE_TOKEN_CHARACTERISTICS["activated_ability_profile"]
    TWO_SAC_SCRY_DRAW = SHARD_TOKEN_CHARACTERISTICS["activated_ability_profile"]
    ONE_TAP_SAC_EXPLORE_CONTROLLED_CREATURE = (
        "one_tap_sac_explore_controlled_creature_v1"
    )
    TAP_COLORLESS_RESTRICTED = "tap_colorless_restricted_v1"
    TAP_SAC_IMPULSE_ONE = "tap_sac_impulse_one_v1"
    ONE_TAP_DISCARD_SAC_DRAW_CARD = BLOOD_TOKEN_CHARACTERISTICS["activated_ability_profile"]
    TWO_TAP_SAC_BASIC_LAND_SEARCH = "two_tap_sac_basic_land_search_v1"
    ONE_TAP_SAC_TARGET_COUNTER = "one_tap_sac_target_counter_v1"


TOKEN_ABILITY_PROFILE_FIELD = "activated_ability_profile"


def _transform_source() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id='ab1',line_index=0,oracle_line='{2}: Transform this token.',
        cost_text='{2}',effect_text='Transform this token.',zones=('battlefield',),
        mana={'GENERIC':2},builtin_semantic_key=DEFINED_TOKEN_TRANSFORM_KEY,
    )


def _any_color_mana(*, tap_source: bool = True) -> ActivatedAbility:
    line = f"{{T}}, {GOLD_TOKEN_MANA_ABILITY}" if tap_source else GOLD_TOKEN_MANA_ABILITY
    cost, _, effect = line.partition(": ")
    return ActivatedAbility(
        ability_id="ab1",
        line_index=0,
        oracle_line=line,
        cost_text=cost,
        effect_text=effect,
        zones=("battlefield",),
        mana=normalize_mana_bundle(None),
        tap_source=tap_source,
        sacrifice_source=True,
        mana_ability=True,
        fixed_mana_outputs=tuple(
            FixedManaMode.from_bundle({color: 1}) for color in "WUBRG"
        ),
    )


def _tap_sac_three_of_one_color() -> ActivatedAbility:
    from .native_rules import native
    native_named_three_mana_token_bundles = native.native_named_three_mana_token_bundles

    cost, _, output = NAMED_THREE_MANA_TOKEN_ABILITY.partition(": ")
    ability = _any_color_mana()
    return replace(
        ability, oracle_line=NAMED_THREE_MANA_TOKEN_ABILITY, cost_text=cost, effect_text=output,
        fixed_mana_outputs=tuple(
            FixedManaMode.from_bundle({color: amount}) for color, amount in native_named_three_mana_token_bundles()
        ),
    )


def _sacrifice_colorless() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1", line_index=0, oracle_line="Sacrifice this token: Add {C}.",
        cost_text="Sacrifice this token", effect_text="Add {C}.", zones=("battlefield",),
        mana=normalize_mana_bundle(None), sacrifice_source=True, mana_ability=True,
        fixed_mana_outputs=(FixedManaMode.from_bundle({"C": 1}),),
    )


def _mana_life() -> ActivatedAbility:
    cost, _, effect = TOKEN_MANA_LIFE_ABILITY.partition(": ")
    return ActivatedAbility(
        ability_id="ab1", line_index=0, oracle_line=TOKEN_MANA_LIFE_ABILITY,
        cost_text=cost, effect_text=effect, zones=("battlefield",), mana=normalize_mana_bundle(None),
        tap_source=True, sacrifice_source=True, mana_ability=True,
        fixed_mana_outputs=tuple(FixedManaMode.from_bundle({color: 1}) for color in "RG"),
        fixed_mana_result=FixedManaResultSpec(GAIN_CONTROLLER_LIFE, 2, schema_version=3),
    )


def _gain_three_life() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1",
        line_index=0,
        oracle_line=FOOD_TOKEN_CHARACTERISTICS["display_text"],
        cost_text="{2}, {T}, Sacrifice this token",
        effect_text="You gain 3 life.",
        zones=("battlefield",),
        mana={"GENERIC": 2},
        tap_source=True,
        sacrifice_source=True,
        builtin_semantic_key="builtin:gain-life:3",
    )


def _draw_card() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1",
        line_index=0,
        oracle_line=CLUE_TOKEN_CHARACTERISTICS["display_text"],
        cost_text="{2}, Sacrifice this token",
        effect_text="Draw a card.",
        zones=("battlefield",),
        mana={"GENERIC": 2},
        sacrifice_source=True,
        builtin_semantic_key="builtin:draw:1",
    )


def _discard_and_draw_card() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1", line_index=0,
        oracle_line=BLOOD_TOKEN_CHARACTERISTICS["display_text"],
        cost_text="{1}, {T}, Discard a card, Sacrifice this token",
        effect_text="Draw a card.", zones=("battlefield",),
        mana={"GENERIC": 1}, tap_source=True, sacrifice_source=True,
        choices=(CostChoice(kind="discard_one", zone="hand",
            predicate=FrozenMap(ObjectQuerySpec(zones=("hand",), owner="$actor", known_to_actor=True).to_dict())),),
        builtin_semantic_key="builtin:draw:1",
    )


def _basic_land_search() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1", line_index=0,
        oracle_line="{2}, {T}, Sacrifice this token: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.",
        cost_text="{2}, {T}, Sacrifice this token",
        effect_text="Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.",
        zones=("battlefield",), mana={"GENERIC": 2}, tap_source=True, sacrifice_source=True,
        builtin_semantic_key="builtin:fixed-basic-land-search:1:tapped",
    )


def _target_counter() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1", line_index=0,
        oracle_line="{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.",
        cost_text="{1}, {T}, Sacrifice this token",
        effect_text="Put a +1/+1 counter on target creature. Activate only as a sorcery.",
        zones=("battlefield",), mana={"GENERIC": 1}, tap_source=True, sacrifice_source=True,
        sorcery_speed=True, builtin_semantic_key="builtin:fixed-target-counter:+1/+1:1",
        target_schema=FrozenMap({"zones": ["battlefield"], "categories": ["permanent"],
            "types_any": ["creature"], "count": 1}),
    )


def _explore_controlled_creature() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1",
        line_index=0,
        oracle_line=(
            "{1}, {T}, Sacrifice this token: Target creature you control "
            "explores. Activate only as a sorcery."
        ),
        cost_text="{1}, {T}, Sacrifice this token",
        effect_text=(
            "Target creature you control explores. Activate only as a sorcery."
        ),
        zones=("battlefield",),
        mana={"GENERIC": 1},
        tap_source=True,
        sacrifice_source=True,
        sorcery_speed=True,
        builtin_semantic_key="builtin:explore-target",
        target_schema=FrozenMap(
            {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller": "you",
                "creature": True,
                "count": 1,
            }
        ),
    )


def _restricted_colorless_mana() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1",
        line_index=0,
        oracle_line=(
            "{T}: Add {C}. This mana can't be spent to cast a nonartifact "
            "spell."
        ),
        cost_text="{T}",
        effect_text=(
            "Add {C}. This mana can't be spent to cast a nonartifact spell."
        ),
        zones=("battlefield",),
        mana=normalize_mana_bundle(None),
        tap_source=True,
        mana_ability=True,
        fixed_mana_outputs=(FixedManaMode.from_bundle({"C": 1}),),
        mana_spend_restriction="nonartifact_spell_prohibited",
    )


def _junk_impulse_one() -> ActivatedAbility:
    return ActivatedAbility(
        ability_id="ab1",
        line_index=0,
        oracle_line=(
            "{T}, Sacrifice this token: Exile the top card of your library. "
            "You may play that card this turn. Activate only as a sorcery."
        ),
        cost_text="{T}, Sacrifice this token",
        effect_text=(
            "Exile the top card of your library. You may play that card this "
            "turn. Activate only as a sorcery."
        ),
        zones=("battlefield",),
        mana=normalize_mana_bundle(None),
        tap_source=True,
        sacrifice_source=True,
        sorcery_speed=True,
        builtin_semantic_key="builtin:fixed-impulse-access:1:turn",
    )


from .rules.red_green_mana_token import ability as red_green_mana_ability

_STANDARD_TOKEN_ABILITIES = {
    StandardTokenAbilityProfile.TAP_RED_GREEN_MANA: (red_green_mana_ability(),),
    StandardTokenAbilityProfile.TWO_TRANSFORM_SOURCE: (_transform_source(),),
    StandardTokenAbilityProfile.TAP_SAC_ANY_COLOR_MANA: (
        _any_color_mana(),
    ),
    StandardTokenAbilityProfile.TAP_ANY_COLOR_MANA: (
        replace(_any_color_mana(), oracle_line=TAP_ANY_COLOR_TOKEN_MANA_ABILITY,
                cost_text="{T}", sacrifice_source=False),
    ),
    StandardTokenAbilityProfile.SAC_ANY_COLOR_MANA: (_any_color_mana(tap_source=False),),
    StandardTokenAbilityProfile.SAC_COLORLESS_MANA: (_sacrifice_colorless(),),
    StandardTokenAbilityProfile.TAP_SAC_MANA_LIFE: (_mana_life(),),
    StandardTokenAbilityProfile.TAP_SAC_THREE_OF_ONE_COLOR: (_tap_sac_three_of_one_color(),),
    StandardTokenAbilityProfile.TWO_TAP_SAC_GAIN_THREE_LIFE: (
        _gain_three_life(),
    ),
    StandardTokenAbilityProfile.TWO_SAC_DRAW_CARD: (
        _draw_card(),
    ),
    StandardTokenAbilityProfile.TWO_SAC_SCRY_DRAW: (
        replace(_draw_card(), oracle_line=SHARD_TOKEN_CHARACTERISTICS["display_text"],
                effect_text="Scry 1, then draw a card.", builtin_semantic_key=SHARD_RESOLUTION_KEY),
    ),
    StandardTokenAbilityProfile.ONE_TAP_SAC_EXPLORE_CONTROLLED_CREATURE: (
        _explore_controlled_creature(),
    ),
    StandardTokenAbilityProfile.TAP_COLORLESS_RESTRICTED: (
        _restricted_colorless_mana(),
    ),
    StandardTokenAbilityProfile.TAP_SAC_IMPULSE_ONE: (
        _junk_impulse_one(),
    ),
    StandardTokenAbilityProfile.ONE_TAP_DISCARD_SAC_DRAW_CARD: (
        _discard_and_draw_card(),
    ),
    StandardTokenAbilityProfile.TWO_TAP_SAC_BASIC_LAND_SEARCH: (_basic_land_search(),),
    StandardTokenAbilityProfile.ONE_TAP_SAC_TARGET_COUNTER: (_target_counter(),),
}


def standard_token_characteristics(
    characteristics: Mapping[str, Any] | None,
    *, active_face: str | None = None,
) -> dict[str, Any]:
    """Lower an explicit typed profile without inspecting a token name."""

    result = dict(characteristics or {})
    copy_exceptions = ()
    if DEFINED_TOKEN_FACES_FIELD in result:
        definition = DefinedTransformingToken.from_dict(result[DEFINED_TOKEN_FACES_FIELD])
        face = definition.current_face(active_face if active_face is not None
                                       else result.get(DEFINED_TOKEN_ACTIVE_FACE_FIELD))
        owned = set(definition.front.characteristics()) | set(definition.back.characteristics())
        for field in owned | {'activated_abilities','ability_fragments',TOKEN_ABILITY_PROFILE_FIELD}:
            result.pop(field, None)
        result.update(face.characteristics())
        result[DEFINED_TOKEN_ACTIVE_FACE_FIELD] = face.name
        if definition.schema_version==1:
            result['activated_abilities'] = []
            result['ability_fragments'] = []
        copy_exceptions = result.get(DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD, ())
        if not isinstance(copy_exceptions, (list, tuple)):
            raise ValueError('Defined token copy exceptions must be an array')
    raw_profile = result.pop(TOKEN_ABILITY_PROFILE_FIELD, None)
    if raw_profile is not None and "activated_abilities" in result and DEFINED_TOKEN_FACES_FIELD not in result:
        raise ValueError(
            "Token ability profiles cannot compete with explicit abilities"
        )
    if raw_profile is not None:
        try:
            profile = StandardTokenAbilityProfile(raw_profile)
        except (TypeError, ValueError) as exc:
            raise ValueError("Unsupported token ability profile") from exc
        result["activated_abilities"] = [ability.to_dict() for ability in _STANDARD_TOKEN_ABILITIES[profile]]
    if DEFINED_TOKEN_UNIFORM_COPY_FIELD in result:
        result.update(validate_uniform_copy_values(result[DEFINED_TOKEN_UNIFORM_COPY_FIELD]))
    if copy_exceptions:
        from .token_copy_recipes import TokenCopyExceptionSpec, apply_copy_exception
        definition = result.pop(DEFINED_TOKEN_FACES_FIELD)
        for raw in copy_exceptions:
            result = apply_copy_exception(result, TokenCopyExceptionSpec.from_dict(raw))
        result[DEFINED_TOKEN_FACES_FIELD] = definition
    return result


__all__ = [
    "StandardTokenAbilityProfile",
    "TOKEN_ABILITY_PROFILE_FIELD",
    "standard_token_characteristics",
]
