from __future__ import annotations

"""Typed fixed-output activated mana abilities.

This is intentionally a closed grammar.  It compiles target-free, nonloyalty
activated mana abilities whose complete output is known before activation.
Dynamic quantities, open restrictions, conditional output, and unknown result
clauses remain outside this family. One closed fixed result uses a separate
version-two descriptor after the selected output.
"""

from dataclasses import replace
import re
from typing import Any

from .fixed_mana_abilities_modes import (
    FIXED_MANA_HANDLER_CAPABILITIES,
    FIXED_MANA_HANDLER_ID,
    FIXED_MANA_RESULT_HANDLER_ID,
    FIXED_MANA_SELECTED_COST_HANDLER_ID,
    FIXED_MANA_SPEND_RULE_HANDLER_ID,
    FixedManaAbilityError,
    FixedManaMode,
    HAND_EXILE_MANA_CAPABILITY,
    HAND_EXILE_MANA_COSTS,
    HAND_EXILE_MANA_HANDLER_ID,
    HAND_EXILE_MANA_RULES,
    LUCK_COUNTER_MANA_CAPABILITY,
    LUCK_COUNTER_MANA_HANDLER_ID,
    LUCK_COUNTER_MANA_OUTPUT,
    MANA_COST_KEYS,
    MANA_KEYS,
    PAID_DISTINCT_PLANESWALKER_MANA_CAPABILITY,
    PLANESWALKER_CAST_MANA_RESTRICTION,
    _ABILITY_ID,
    _ANY_COLOR,
    _DISTINCT_COLOR_PAIR_TEXT,
    _SPEND_RESTRICTION_MARKERS,
    _SYMBOL_GROUP,
    _colored_mana_modes,
    _distinct_source,
    _exact_fields,
    _fixed_hybrid_filter_modes,
    _luck_counter_color_output,
    _parse_fixed_mana_modes,
    _parse_specified_color_combination,
    _restricted_modes_are_closed,
    _selected_mana_choice_is_closed,
    _supported_activation_constraints,
    _supports_paid_color_filter,
    _symbol_bundle as _default_symbol_bundle,
    _without_activation_restriction,
    _without_spend_restriction,
    distinct_color_pair_modes,
    is_hand_exile_mana_text,
    supports_fixed_mana_price,
    supports_hybrid_filter_price,
    supports_paid_distinct_planeswalker_mana,
    supports_paid_five_color_combination,
    supports_sacrifice_distinct_color_mana,
    supports_tap_only_distinct_color_mana,
)
from .fixed_mana_abilities_spec import FixedActivatedManaAbilitySpec
from .fixed_mana_results import (
    DISCARD_HAND_MANA_SOURCE,
    EXERT_MANA_SOURCE,
    FixedManaResultSpec,
    GAIN_CONTROLLER_LIFE,
    LOSE_LIFE_ALL,
    SOURCE_COUNTER_MANA_RESULTS,
)
from .fixed_mana_spend_templates import fixed_mana_spend_rule_template
from .mana_spend_rules import decode_mana_spend_rule
from .native_rules import native
from .next_cast_library_model import (
    NEXT_CAST_LIBRARY_ACCESS,
    NEXT_CAST_LIBRARY_MANA_RESULT_VERSION,
    printed_next_cast_library_mana,
)
from .replacement.immutable import FrozenMap
from .rules.exert_mana import (
    EXERT_MANA_HANDLER_ID,
    EXERT_MANA_PRICE,
    EXERT_MANA_RESTRICTION,
    has_exact_exert_mana_text,
)
from .rules.forage_mana import (
    HANDLER_ID as FORAGE_MANA_HANDLER_ID,
    forage_mana_modes,
    has_forage_mana_choice,
)
from .rules.whole_hand_mana import (
    HANDLER_ID as WHOLE_HAND_MANA_HANDLER_ID,
    whole_hand_mana_text,
)


def _five_colored_mana_modes() -> tuple[FixedManaMode, ...]:
    return _colored_mana_modes(5)


def _specified_color_combination(text: str) -> tuple[FixedManaMode, ...] | None:
    return _parse_specified_color_combination(text)


def _symbol_bundle(text: str) -> FixedManaMode:
    return _default_symbol_bundle(text)


def fixed_mana_modes_from_effect(
    effect_text: str,
) -> tuple[FixedManaMode, ...] | None:
    """Compile the complete fixed output clause or return ``None``."""
    return _parse_fixed_mana_modes(
        effect_text,
        five_color_fn=_five_colored_mana_modes,
        specified_color_fn=_specified_color_combination,
        symbol_bundle_fn=_symbol_bundle,
    )


def _life_modes_match(result, modes):
    if result.kind == LOSE_LIFE_ALL:
        return modes == fixed_mana_modes_from_effect("Add one mana of any color.")
    if result.schema_version == 3:
        return len(modes) == 1
    printed = native.conditional_mana_life_output(result.schema_version, result.amount)
    return printed is not None and modes == fixed_mana_modes_from_effect(printed)


def _fixed_mana_result_from_tail(ability, tail: str, source_name: str, *, output, restriction) -> FixedManaResultSpec | None:
    from .rules.source_references import SourceReferenceSpec

    if tail.strip().casefold() == "each player loses 1 life." and output.casefold() == "add one mana of any color":
        return FixedManaResultSpec(LOSE_LIFE_ALL, 1, schema_version=16)
    gain = re.fullmatch(r"\s*You gain (?P<amount>[1-9]|1[0-9]|20) life\.\s*", tail, re.I)
    if gain is not None:
        return FixedManaResultSpec(GAIN_CONTROLLER_LIFE, int(gain["amount"]), schema_version=3)
    if conditional := native.conditional_mana_life_clause(output, tail):
        version, amount = conditional
        return FixedManaResultSpec(GAIN_CONTROLLER_LIFE, amount, schema_version=version)
    named = "|" + SourceReferenceSpec(source_name).regex_pattern if source_name else ""
    subject = rf"(?:this (?:artifact|creature|land|permanent){named})"
    counter = native.native_mana_counter_result_parts(tail)
    if counter is not None:
        from .rules.mana_point_result import is_unmodified_counter_mana

        name, receiver = counter
        if re.fullmatch(subject, receiver, re.I) is None or not is_unmodified_counter_mana(
            ability, restriction, output.strip(), name
        ):
            return None
        version, operation = next(
            (version, details[1]) for version, details in SOURCE_COUNTER_MANA_RESULTS.items()
            if details[0] == name
        )
        return FixedManaResultSpec(operation, 1, schema_version=version, counter_name=name)
    tail_low = tail.casefold()
    damage = (
        re.fullmatch(rf"\s*{subject} deals (?P<amount>[1-9][0-9]*) damage to you\.\s*", tail, re.I)
        if "damage to you" in tail_low else None
    )
    if damage is not None:
        return FixedManaResultSpec("damage_controller", int(damage["amount"]))
    if (
        "untap" in tail_low
        and re.fullmatch(rf"\s*{subject} doesn['’]t untap during your next untap step\.\s*", tail, re.I)
    ):
        return FixedManaResultSpec("skip_actor_untap")
    depletion = (
        re.fullmatch(
            rf"\s*If there are no (?P<counter>[a-z][a-z -]*) counters on {subject}, sacrifice it\.\s*",
            tail, re.I,
        )
        if "if there are no" in tail_low else None
    )
    counter_cost = ability.source_counter_removal_cost
    if (
        depletion is not None and counter_cost is not None and counter_cost.schema_version == 1
        and counter_cost.counter_name == depletion["counter"].casefold()
    ):
        return FixedManaResultSpec("sacrifice_if_no_counters", schema_version=2, counter_name=counter_cost.counter_name)
    return None


def _compile_exert_mana_ability(ability):
    if (
        not has_exact_exert_mana_text(ability.cost_text, ability.effect_text)
        or ability.zones != ("battlefield",) or not ability.mana_ability or not ability.tap_source
        or dict(ability.mana) != EXERT_MANA_PRICE
        or tuple(ability.uncompiled_costs) not in ((), ("Exert this land",))
        or any((
            ability.complex_symbols, ability.untap_source, ability.discard_source,
            ability.sacrifice_source, ability.exile_source, ability.life_payment, ability.energy_payment,
            ability.random_discard_payment, ability.choices, ability.activation_limit, ability.activation_conditions,
            ability.source_counter_removal_cost, ability.loyalty_delta is not None, ability.target_schema,
            ability.sorcery_speed, ability.builtin_semantic_key, ability.mana_cost_options,
            ability.source_counter_placement_cost, ability.waterbend, ability.forecast,
            ability.ability_local_mana_reduction, ability.mill_library_cost,
        ))
    ):
        return None
    return FixedActivatedManaAbilitySpec(
        ability_id=ability.ability_id, line_index=ability.line_index, oracle_line=ability.oracle_line,
        cost_text=ability.cost_text, effect_text=ability.effect_text, mana_cost=FrozenMap(ability.mana),
        tap_source=True, sacrifice_source=False, life_payment=0, modes=(FixedManaMode(red=2),),
        spend_restriction=EXERT_MANA_RESTRICTION, result=FixedManaResultSpec(EXERT_MANA_SOURCE, schema_version=5),
    )


def _compile_forage_mana_ability(ability):
    from .rules.forage import validate_forage_activation

    try:
        validate_forage_activation(ability)
    except ValueError:
        return None
    if not ability.mana_ability or any((
        ability.activation_limit, ability.activation_conditions,
        ability.target_schema, ability.sorcery_speed, ability.builtin_semantic_key,
        ability.mana_spend_restriction, ability.source_counter_placement_cost,
        ability.random_discard_payment, ability.mill_library_cost, ability.granting_attachment_payment,
        ability.forecast, ability.ability_local_mana_reduction, ability.variable_colored_reveal_price,
    )):
        return None
    return FixedActivatedManaAbilitySpec(
        ability_id=ability.ability_id, line_index=ability.line_index, oracle_line=ability.oracle_line,
        cost_text=ability.cost_text, effect_text=ability.effect_text, mana_cost=FrozenMap(ability.mana),
        tap_source=True, sacrifice_source=False, life_payment=0, modes=forage_mana_modes(), choices=ability.choices,
    )


def _compile_whole_hand_mana_ability(ability):
    if (
        not whole_hand_mana_text(ability.cost_text, ability.effect_text)
        or ability.zones != ("battlefield",) or not ability.mana_ability or not ability.sacrifice_source
        or tuple(ability.uncompiled_costs) not in ((), ("Discard your hand",))
        or any(ability.mana.values())
        or any((
            ability.tap_source, ability.untap_source, ability.exile_source,
            ability.discard_source, ability.complex_symbols, ability.life_payment, ability.energy_payment,
            ability.random_discard_payment, ability.choices, ability.activation_limit, ability.activation_conditions,
            ability.source_counter_removal_cost, ability.loyalty_delta is not None, ability.target_schema,
            ability.sorcery_speed, ability.builtin_semantic_key, ability.mana_cost_options,
            ability.source_counter_placement_cost, ability.waterbend, ability.forecast,
            ability.ability_local_mana_reduction, ability.mill_library_cost,
        ))
    ):
        return None
    return FixedActivatedManaAbilitySpec(
        ability_id=ability.ability_id, line_index=ability.line_index, oracle_line=ability.oracle_line,
        cost_text=ability.cost_text, effect_text=ability.effect_text, mana_cost=FrozenMap(ability.mana),
        tap_source=False, sacrifice_source=True, life_payment=0,
        modes=fixed_mana_modes_from_effect("Add three mana of any one color."),
        result=FixedManaResultSpec(DISCARD_HAND_MANA_SOURCE, schema_version=6),
    )


def _compile_double_unspent_mana_ability(
    ability: Any,
) -> FixedActivatedManaAbilitySpec | None:
    from .fixed_mana_results import DOUBLE_UNSPENT_MANA

    if (
        not ability.mana_ability or not ability.compiled_cost or ability.zones != ("battlefield",)
        or ability.sorcery_speed or ability.target_schema is not None
        or ability.complex_symbols or ability.untap_source or ability.discard_source or ability.exile_source
        or ability.energy_payment or ability.loyalty_delta is not None or ability.random_discard_payment
        or ability.builtin_semantic_key is not None or ability.generic_reduction_per_legendary_creature
    ):
        return None
    return FixedActivatedManaAbilitySpec(
        ability_id=ability.ability_id, line_index=ability.line_index, oracle_line=ability.oracle_line,
        cost_text=ability.cost_text, effect_text=ability.effect_text, mana_cost=FrozenMap(ability.mana),
        tap_source=ability.tap_source, sacrifice_source=ability.sacrifice_source,
        life_payment=ability.life_payment, modes=(),
        result=FixedManaResultSpec(DOUBLE_UNSPENT_MANA, schema_version=7),
        spend_restriction=ability.mana_spend_restriction, choices=ability.choices,
        activation_limit=ability.activation_limit, activation_conditions=ability.activation_conditions,
        source_counter_removal_cost=ability.source_counter_removal_cost,
        source_counter_placement_cost=ability.source_counter_placement_cost,
        mana_cost_options=ability.mana_cost_options,
    )


def _fixed_mana_ability_compile_eligible(
    ability: Any,
    *,
    hand_exile: bool,
    restriction: str | None,
    typed_spend: Any,
    result: FixedManaResultSpec | None,
    modes: tuple[FixedManaMode, ...],
) -> bool:
    if hand_exile and any((
        ability.activation_limit, ability.activation_conditions,
        ability.source_counter_removal_cost, ability.mana_cost_options,
        ability.boast, ability.forecast, ability.saddle_threshold,
        ability.waterbend, ability.source_counter_placement_cost,
    )):
        return False
    if result is not None and result.kind in {GAIN_CONTROLLER_LIFE, LOSE_LIFE_ALL} and (
        ability.cost_text != "{T}" or not ability.tap_source or any(ability.mana.values()) or not _life_modes_match(result, modes)
        or any((
            ability.sacrifice_source, ability.life_payment, restriction, ability.choices,
            ability.activation_limit, ability.activation_conditions, ability.source_counter_removal_cost,
            ability.mana_cost_options,
        ))
    ):
        return False
    return not (
        not ability.mana_ability
        or not ability.compiled_cost
        or ability.zones != (("hand",) if hand_exile else ("battlefield",))
        or ability.complex_symbols
        or ability.untap_source
        or ability.discard_source
        or ability.exile_source != hand_exile
        or (ability.energy_payment and (
            (ability.cost_text, ability.effect_text) != {
                1: ("{T}, Pay {E}", "Add one mana of any color."),
                3: ("{T}, Pay {E}{E}{E}", "Add three mana in any combination of colors."),
            }.get(ability.energy_payment) or not ability.tap_source
            or any(ability.mana.values()) or any((
                ability.life_payment, ability.sacrifice_source, ability.choices,
                restriction, ability.activation_limit, ability.activation_conditions,
                ability.source_counter_removal_cost, ability.mana_cost_options,
            ))
        ))
        or ability.random_discard_payment
        or ability.loyalty_delta is not None
        or (ability.choices and (len(ability.choices) != 1 or not _selected_mana_choice_is_closed(ability.choices[0])))
        or ability.uncompiled_costs
        or ability.sorcery_speed
        or ability.generic_reduction_per_legendary_creature
        or (ability.builtin_semantic_key is not None and not (
            result is not None and result.kind == "damage_controller"
            and ability.builtin_semantic_key == f"builtin:mana-result-damage-controller:{result.amount}"
        ))
        or (result is not None and (ability.sacrifice_source or ability.choices))
        or (typed_spend is not None and (
            result is not None or ability.choices
            or ability.sacrifice_source and decode_mana_spend_rule(restriction).requires_choice
        ))
        or ability.target_schema is not None
        or ability.crew_threshold is not None
        or not _supported_activation_constraints(ability)
    )


def compile_fixed_activated_mana_ability(
    ability: Any,
    *, source_name: str = "",
) -> FixedActivatedManaAbilitySpec | None:
    """Lower one parsed ability when this family's entire contract closes."""

    from .fixed_mana_results import double_unspent_mana_text

    if double_unspent_mana_text(ability.cost_text, ability.effect_text):
        return _compile_double_unspent_mana_ability(ability)
    if has_forage_mana_choice(ability):
        return _compile_forage_mana_ability(ability)
    if exert := _compile_exert_mana_ability(ability):
        return exert
    if whole := _compile_whole_hand_mana_ability(ability):
        return whole
    if getattr(ability, "mill_library_cost", 0):
        return None
    oracle_line = str(ability.oracle_line).strip()
    if oracle_line.startswith("(") and oracle_line.endswith(")"):
        # Parenthesized Oracle text is reminder text, not an executable printed
        # ability. Basic land types grant their intrinsic abilities through a
        # separate rules owner and must not be promoted by this family.
        return None
    effect_text = " ".join(str(ability.effect_text).split())
    effect_text = _without_activation_restriction(ability, effect_text, source_name=source_name)
    if effect_text is None:
        return None
    typed_spend = fixed_mana_spend_rule_template(effect_text)
    if typed_spend is None:
        restriction = ability.mana_spend_restriction
        base_effect = _without_spend_restriction(effect_text, restriction)
    else:
        base_effect, restriction = typed_spend
    if base_effect is None:
        return None
    result = None
    luck_counter_color_choice = _luck_counter_color_output(ability, base_effect, source_name)
    modes = fixed_mana_modes_from_effect("Add {C}." if luck_counter_color_choice else base_effect)
    if modes is None:
        output, separator, tail = base_effect.partition(".")
        if printed_next_cast_library_mana(ability.cost_text, effect_text):
            result = FixedManaResultSpec(
                NEXT_CAST_LIBRARY_ACCESS, schema_version=NEXT_CAST_LIBRARY_MANA_RESULT_VERSION,
            )
        elif separator:
            result = _fixed_mana_result_from_tail(ability, tail, source_name, output=output, restriction=restriction)
        if result is not None:
            modes = fixed_mana_modes_from_effect(output.strip() + ".")
    if modes is None or not _restricted_modes_are_closed(
        restriction,
        modes,
    ):
        return None
    if modes == distinct_color_pair_modes():
        pair_ability = replace(
            ability, fixed_mana_outputs=modes, mana_spend_restriction=restriction, fixed_mana_result=result,
        )
        if not (
            supports_paid_distinct_planeswalker_mana(pair_ability)
            or supports_tap_only_distinct_color_mana(pair_ability)
            or supports_sacrifice_distinct_color_mana(pair_ability)
        ):
            return None
    hand_exile = (
        ability.zones == ("hand",) and ability.exile_source
        and is_hand_exile_mana_text(ability.cost_text, ability.effect_text)
    )
    if not _fixed_mana_ability_compile_eligible(
        ability,
        hand_exile=hand_exile,
        restriction=restriction,
        typed_spend=typed_spend,
        result=result,
        modes=modes,
    ):
        return None
    return FixedActivatedManaAbilitySpec(
        ability_id=ability.ability_id,
        line_index=ability.line_index,
        oracle_line=ability.oracle_line,
        cost_text=ability.cost_text,
        effect_text=ability.effect_text,
        mana_cost=FrozenMap(
            {key: int(ability.mana.get(key, 0)) for key in MANA_COST_KEYS}
        ),
        tap_source=ability.tap_source,
        sacrifice_source=ability.sacrifice_source,
        life_payment=ability.life_payment,
        energy_payment=ability.energy_payment,
        modes=modes,
        spend_restriction=restriction,
        activation_limit=ability.activation_limit,
        activation_conditions=tuple(ability.activation_conditions),
        source_counter_removal_cost=ability.source_counter_removal_cost,
        source_counter_placement_cost=ability.source_counter_placement_cost,
        result=result,
        choices=tuple(ability.choices),
        mana_cost_options=ability.mana_cost_options,
        luck_counter_color_choice=luck_counter_color_choice,
        exile_source_from_hand=hand_exile,
    )


def fixed_mana_handler_descriptor(
    spec: FixedActivatedManaAbilitySpec,
) -> dict[str, Any]:
    if has_forage_mana_choice(spec):
        handler_id, version = FORAGE_MANA_HANDLER_ID, 8
    elif spec.result is not None and spec.result.kind == EXERT_MANA_SOURCE:
        handler_id, version = EXERT_MANA_HANDLER_ID, 7
    elif spec.exile_source_from_hand:
        handler_id, version = HAND_EXILE_MANA_HANDLER_ID, 6
    elif spec.luck_counter_color_choice:
        handler_id, version = LUCK_COUNTER_MANA_HANDLER_ID, 5
    elif decode_mana_spend_rule(spec.spend_restriction) is not None:
        handler_id, version = FIXED_MANA_SPEND_RULE_HANDLER_ID, 4
    elif spec.choices:
        handler_id, version = FIXED_MANA_SELECTED_COST_HANDLER_ID, 3
    elif spec.result is not None:
        if spec.result.kind == DISCARD_HAND_MANA_SOURCE:
            handler_id, version = WHOLE_HAND_MANA_HANDLER_ID, 9
        else:
            handler_id, version = FIXED_MANA_RESULT_HANDLER_ID, 2
    else:
        handler_id, version = FIXED_MANA_HANDLER_ID, 1
    return {
        "handler_id": handler_id,
        "schema_version": version,
        "event": "activate",
        "ability": spec.to_dict(),
    }


__all__ = [
    "FIXED_MANA_HANDLER_CAPABILITIES",
    "FIXED_MANA_HANDLER_ID",
    "FixedActivatedManaAbilitySpec",
    "FixedManaAbilityError",
    "FixedManaMode",
    "compile_fixed_activated_mana_ability",
    "fixed_mana_handler_descriptor",
    "fixed_mana_modes_from_effect",
]
