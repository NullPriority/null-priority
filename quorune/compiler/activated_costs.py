from __future__ import annotations

from dataclasses import replace

from ..activated_ability_descriptor import (
    SOURCE_COUNTER_PLACEMENT_CAPABILITY, SOURCE_COUNTER_PLACEMENT_FIELD,
    SOURCE_HAND_RETURN_CAPABILITY, SOURCE_HAND_RETURN_FIELD, source_hand_return_mana_price,
    SOURCE_LIBRARY_BOTTOM_CAPABILITY, SOURCE_LIBRARY_BOTTOM_FIELD, SOURCE_LIBRARY_BOTTOM_TEXT, TOP_LIBRARY_EXILE_FIELD,
    normalize_source_library_bottom_cost, source_library_bottom_mana_price,
)
from . import regex_working_set as re
from typing import Any, Mapping, Sequence

from ..abilities import ActivatedAbility, ActivationLimit, parse_activated_abilities
from ..activated_ability_descriptor import ABILITY_LOCAL_MANA_REDUCTION_FIELD
from ..activation_cost_modifiers import ability_local_mana_reduction_capabilities
from ..activation_usage import ACTIVATION_ONCE_PER_TURN_CAPABILITY, ACTIVATION_TWICE_PER_TURN_CAPABILITY
from ..activation_usage import ACTIVATION_ONCE_PER_OBJECT_CAPABILITY
from ..power_up_model import POWER_UP_CAPABILITY
from ..boast import BOAST_CAPABILITY
from ..activation_condition_model import (
    ACTIVATION_PHASE_CONDITION_CAPABILITY,
    ACTIVATION_PUBLIC_QUERY_CAPABILITY,
    END_COMBAT_ACTIVATION_CAPABILITY,
    CLASS_LEVEL_ACTIVATION_CAPABILITY,
    PUBLIC_ACTIVATION_FIELD,
    SHARED_LAND_NAME_ACTIVATION_CAPABILITY,
    ActivationConditionKind,
    PublicActivationTiming,
    public_activation_descriptor,
)


_PUBLIC_ACTIVATION_TAIL = re.compile(
    r'(?P<body>[^:\n]+:\s*.+?[\."\u201d])\s+Any player may activate this ability'
    r"(?: but only (?P<window>as a sorcery|during any upkeep step|during their draw step))?\.",
    re.IGNORECASE,
)
_PUBLIC_ACTIVATION_WINDOWS = {
    "": PublicActivationTiming.PRIORITY,
    "as a sorcery": PublicActivationTiming.SORCERY,
    "during any upkeep step": PublicActivationTiming.ANY_UPKEEP,
    "during their draw step": PublicActivationTiming.ACTIVATORS_DRAW_STEP,
}


_OPPONENTS_ACTIVATION_TAIL = re.compile(
    r"(?P<body>[^:\n]+:\s*.+?\.)\s+Only your opponents may activate this ability"
    r"(?P<sorcery> and only as a sorcery)?\.",
    re.IGNORECASE,
)


def public_activation_material(
    line: str, *, card_name: str, keywords: Sequence[str],
) -> tuple[str, PublicActivationTiming | None]:
    stripped = line.strip()
    opp_match = _OPPONENTS_ACTIVATION_TAIL.fullmatch(stripped)
    if opp_match is not None:
        timing = (
            PublicActivationTiming.OPPONENTS_SORCERY
            if opp_match["sorcery"]
            else PublicActivationTiming.OPPONENTS_PRIORITY
        )
        material = opp_match["body"] + (
            " Activate only as a sorcery." if timing.is_sorcery else ""
        )
        abilities = parse_activated_abilities(card_name=card_name, oracle_text=material, keywords=keywords)
        if (len(abilities) != 1 or abilities[0].zones != ("battlefield",) or abilities[0].mana_ability
                or abilities[0].sorcery_speed != timing.is_sorcery):
            return line, None
        return material, timing
    match = _PUBLIC_ACTIVATION_TAIL.fullmatch(stripped)
    if match is None:
        return line, None
    timing = _PUBLIC_ACTIVATION_WINDOWS[(match["window"] or "").casefold()]
    material = match["body"] + (" Activate only as a sorcery." if timing.is_sorcery else "")
    abilities = parse_activated_abilities(card_name=card_name, oracle_text=material, keywords=keywords)
    if (len(abilities) != 1 or abilities[0].zones != ("battlefield",) or abilities[0].mana_ability
            or abilities[0].sorcery_speed != timing.is_sorcery):
        return line, None
    return material, timing


def parse_compiled_activated_abilities(
    *, card_name: str, oracle_text: str, keywords: Sequence[str],
) -> tuple[ActivatedAbility, ...]:
    material = "\n".join(
        public_activation_material(line, card_name=card_name, keywords=keywords)[0]
        for line in oracle_text.splitlines()
    )
    return _parse_compiled_activation_material(material, card_name=card_name, keywords=keywords)


def parse_compiled_activation_line(
    line: str, *, card_name: str, keywords: Sequence[str],
) -> tuple[tuple[ActivatedAbility, ...], PublicActivationTiming | None]:
    material, timing = public_activation_material(line, card_name=card_name, keywords=keywords)
    return _parse_compiled_activation_material(material, card_name=card_name, keywords=keywords), timing


def _parse_compiled_activation_material(material, *, card_name, keywords):
    from .announced_reinforce_nodes import parse_reinforce_activation_material
    abilities = parse_reinforce_activation_material(material, card_name=card_name, keywords=keywords)
    return tuple(_compile_fixed_activation_costs(ability, card_name) for ability in abilities)


def specialize_copy_price(ability):
    from ..rules import artifact_model_activation as model
    from ..rules.imprint_tokens import defined_price

    if model.kind(ability) == "paid":
        return replace(ability, choices=model.choices(), uncompiled_costs=())
    if ability.linked_exile_mana_value:
        return ability
    if defined_price(ability) and ability.complex_symbols == ("X",):
        return replace(ability, complex_symbols=(), linked_exile_mana_value=True)


def _compile_fixed_activation_costs(ability, card_name):
    if (copy_price := specialize_copy_price(ability)) is not None:
        return copy_price
    ability = _compile_commander_identity_life_cost(ability)
    from .public_quantity_activation_costs import compile_ability_local_mana_reduction

    ability = compile_ability_local_mana_reduction(ability, source_name=card_name)
    ability = _compile_source_equipment_unattach_cost(ability)
    ability = fixed_source_library_bottom_cost(ability)
    ability = fixed_source_hand_return_cost(ability, card_name)
    if tuple(part.casefold() for part in ability.uncompiled_costs) == ("discard your hand",):
        try:
            return replace(ability, discard_hand=True, uncompiled_costs=())
        except ValueError:
            return ability
    if len(ability.uncompiled_costs) == 1 and ability.uncompiled_costs[0].casefold().startswith("exert "):
        from ..rules.source_references import SourceReferenceSpec

        subject = ability.uncompiled_costs[0][6:]
        if subject.casefold() == "this creature" or SourceReferenceSpec(card_name).matches(subject):
            try:
                return replace(ability, exert_source=True, uncompiled_costs=())
            except ValueError:
                return ability
    return fixed_untap_creature_cost(fixed_library_top_exile_cost(ability))


def _compile_source_equipment_unattach_cost(ability):
    from ..granted_activation_model import GrantingAttachmentPayment, GrantingAttachmentPaymentKind
    from ..util import ORDINARY_FIXED_MANA_PATTERN

    if not re.fullmatch(rf"{ORDINARY_FIXED_MANA_PATTERN},\s*Unattach this Equipment", ability.cost_text, re.I):
        return ability
    try:
        return replace(ability, uncompiled_costs=(),
                       granting_attachment_payment=GrantingAttachmentPayment(GrantingAttachmentPaymentKind.UNATTACH_SOURCE))
    except ValueError:
        return ability


def _compile_commander_identity_life_cost(ability: ActivatedAbility) -> ActivatedAbility:
    from ..rules.activation.commander_identity_life import PRICE_CLAUSE, uses_commander_identity_life

    if not uses_commander_identity_life(ability):
        return ability
    remaining = tuple(" ".join(clause.casefold().replace("’", "'").split())
                      for clause in ability.uncompiled_costs)
    return replace(ability, uncompiled_costs=()) if remaining == (PRICE_CLAUSE,) else ability


def fixed_library_top_exile_cost(ability: ActivatedAbility) -> ActivatedAbility:
    def normalize(value):
        return " ".join(value.casefold().split())

    cost = "exile the top card of your library"
    if normalize(ability.cost_text) != cost or tuple(map(normalize, ability.uncompiled_costs)) != (cost,):
        return ability
    try:
        return replace(ability, exile_library_top=True, uncompiled_costs=())
    except ValueError:
        return ability


def fixed_source_library_bottom_cost(ability: ActivatedAbility) -> ActivatedAbility:
    missing = tuple(map(normalize_source_library_bottom_cost, ability.uncompiled_costs))
    if missing != (SOURCE_LIBRARY_BOTTOM_TEXT,) or source_library_bottom_mana_price(ability.cost_text) != dict(ability.mana):
        return ability
    try:
        return replace(ability, source_library_bottom=True, uncompiled_costs=())
    except ValueError:
        return ability


def fixed_source_hand_return_cost(ability: ActivatedAbility, source_name: str) -> ActivatedAbility:
    if len(ability.uncompiled_costs) != 1:
        return ability
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_pattern

    source = f"{source_self_permanent_pattern()}|{SourceReferenceSpec(source_name).regex_pattern}"
    if source_hand_return_mana_price(
        ability.cost_text, source_pattern=source, tap_source=ability.tap_source,
    ) != dict(ability.mana):
        return ability
    try:
        return replace(ability, source_hand_return=True, uncompiled_costs=())
    except ValueError:
        return ability


def fixed_untap_creature_cost(ability: ActivatedAbility) -> ActivatedAbility:
    from ..abilities import CostChoice
    from ..rules.selected_untap_price import COST_KIND, printed_untap_cost

    if len(ability.uncompiled_costs) != 1 or ability.choices:
        return ability
    price = printed_untap_cost(ability.cost_text)
    if price is None or price[0] != dict(ability.mana):
        return ability
    try:
        return replace(ability, choices=(CostChoice(COST_KIND, count=price[1]),), uncompiled_costs=())
    except ValueError:
        return ability


def _selected_object_cost_capabilities(ability: ActivatedAbility) -> list[str]:
    additional: list[str] = []
    if any(
        choice.fixed_zone_change_cost() is not None
        for choice in ability.choices
    ):
        additional.append("activation.selected_zone_change.fixed")
    if any(
        choice.fixed_tap_cost() is not None for choice in ability.choices
    ):
        additional.append("activation.selected_tap.fixed")
    if any(choice.fixed_tap_cost() is not None and choice.fixed_tap_cost().schema_version == 2 for choice in ability.choices):
        from ..rules.activation_costs import COLORED_TAP_ACTIVATION_CAPABILITY
        additional.append(COLORED_TAP_ACTIVATION_CAPABILITY)
    if any(choice.tap_schema_version == 3 for choice in ability.choices):
        from ..rules.activation_costs import LEGENDARY_TAP_ACTIVATION_CAPABILITY
        additional.append(LEGENDARY_TAP_ACTIVATION_CAPABILITY)
    from ..keyword_sacrifice_cost_model import KEYWORD_SACRIFICE_CAPABILITY, KEYWORD_SACRIFICE_COST_VERSION
    from ..rules.named_sacrifice_cost_model import NAMED_SACRIFICE_CAPABILITY, NAMED_SACRIFICE_COST_VERSION
    if any(choice.sacrifice_schema_version == KEYWORD_SACRIFICE_COST_VERSION for choice in ability.choices):
        additional.append(KEYWORD_SACRIFICE_CAPABILITY)
    if any(choice.sacrifice_schema_version == NAMED_SACRIFICE_COST_VERSION for choice in ability.choices):
        additional.append(NAMED_SACRIFICE_CAPABILITY)
    from ..rules.chosen_type_sacrifice import CHOSEN_TYPE_CAPABILITY, CHOSEN_TYPE_PRICE
    if any(choice.sacrifice_schema_version == CHOSEN_TYPE_PRICE for choice in ability.choices):
        additional.append(CHOSEN_TYPE_CAPABILITY)
    from ..rules.land_subtype_sacrifice import LAND_SUBTYPE_PAIR_CAPABILITY, LAND_SUBTYPE_PAIR_VERSION
    if any(choice.sacrifice_schema_version == LAND_SUBTYPE_PAIR_VERSION for choice in ability.choices):
        additional.append(LAND_SUBTYPE_PAIR_CAPABILITY)
    return additional


def _activation_limit_capabilities(ability: ActivatedAbility) -> list[str]:
    additional: list[str] = []
    if ability.activation_limit is ActivationLimit.EXHAUST_ONCE:
        additional.append("activation.exhaust.once_per_object")
    if ability.activation_limit is ActivationLimit.ONCE_PER_TURN:
        additional.append(ACTIVATION_ONCE_PER_TURN_CAPABILITY)
    if ability.activation_limit is ActivationLimit.TWICE_PER_TURN:
        additional.append(ACTIVATION_TWICE_PER_TURN_CAPABILITY)
    if ability.activation_limit is ActivationLimit.ONCE_PER_OBJECT:additional.append(ACTIVATION_ONCE_PER_OBJECT_CAPABILITY)
    return additional


def _activation_condition_capabilities(ability: ActivatedAbility) -> list[str]:
    additional: list[str] = []
    condition_kinds = {
        condition.kind for condition in ability.activation_conditions
    }
    if condition_kinds.intersection(
        {
            ActivationConditionKind.CONTROLLERS_UPKEEP,
            ActivationConditionKind.ANY_UPKEEP,
            ActivationConditionKind.CONTROLLERS_TURN_BEFORE_ATTACKERS,
        }
    ):
        additional.append(ACTIVATION_PHASE_CONDITION_CAPABILITY)
    if ActivationConditionKind.END_OF_COMBAT_STEP in condition_kinds:
        additional.append(END_COMBAT_ACTIVATION_CAPABILITY)
    if ActivationConditionKind.GRAVEYARD_DISTINCT_PERMANENT_TYPES in condition_kinds:
        from ..rules.activation.conditions import GRAVEYARD_PERMANENT_TYPES_CAPABILITY
        additional.append(GRAVEYARD_PERMANENT_TYPES_CAPABILITY)
    if ActivationConditionKind.PUBLIC_QUERY_COUNT in condition_kinds:
        additional.append(ACTIVATION_PUBLIC_QUERY_CAPABILITY)
    if ActivationConditionKind.CONTROLS_THREE_SAME_NAMED_LANDS in condition_kinds:
        additional.append(SHARED_LAND_NAME_ACTIVATION_CAPABILITY)
    if condition_kinds & {ActivationConditionKind.CONTROLLER_CAST_INSTANT_SORCERY_THIS_TURN,ActivationConditionKind.OPPONENT_LOST_LIFE_THIS_TURN}:
        from ..rules.activation.turn_event_conditions import ACTIVATION_TURN_EVENT_CAPABILITY
        additional.append(ACTIVATION_TURN_EVENT_CAPABILITY)
    if ActivationConditionKind.CLASS_LEVEL_EQUALS in condition_kinds:
        additional.append(CLASS_LEVEL_ACTIVATION_CAPABILITY)
    if ActivationConditionKind.CONTROLLER_HAS_CITYS_BLESSING in condition_kinds:
        additional.append('activation.condition.citys_blessing')
    return additional


def _trailing_source_cost_capabilities(ability: ActivatedAbility) -> list[str]:
    additional: list[str] = []
    if ability.mana_cost_options:
        additional.append("activation.mana_cost.fixed_complex")
    if not ability.mana_ability and (
        ability.discard_source
        or ability.sacrifice_source
        or ability.exile_source
    ):
        additional.append("activation.source_zone_change.fixed")
    additional.extend(_selected_object_cost_capabilities(ability))
    if ability.source_counter_placement_cost is not None:
        from ..activated_ability_descriptor import (
            SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY, SOURCE_MINUS_ZERO_MINUS_ONE_COST,
        )
        additional.append(
            SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY
            if ability.source_counter_placement_cost == SOURCE_MINUS_ZERO_MINUS_ONE_COST
            else SOURCE_COUNTER_PLACEMENT_CAPABILITY
        )
    if ability.source_library_bottom:
        additional.append(SOURCE_LIBRARY_BOTTOM_CAPABILITY)
    if ability.source_hand_return:
        additional.append(SOURCE_HAND_RETURN_CAPABILITY)
    if ability.exert_source:
        additional.append("untap.step.exert_player")
    if ability.discard_hand:
        additional.extend(("zone.discard.whole_hand", "zone.change.destination_replacement"))
    if ability.exile_library_top:
        from ..rules.controller_top_exile_activation import PAID_TOP_EXILE_COUNTER_CAPABILITY
        additional.append(PAID_TOP_EXILE_COUNTER_CAPABILITY)
    if ability.mill_library_cost:
        from ..rules.activation.mill_library_cost import MILL_LIBRARY_ACTIVATION_COST_CAPABILITY
        additional.append(MILL_LIBRARY_ACTIVATION_COST_CAPABILITY)
    return additional


def activated_ability_cost_capabilities(
    ability: ActivatedAbility,
) -> tuple[str, ...]:
    """Return the reviewed capability owners for one typed activation cost."""

    additional: list[str] = []
    from ..rules.selected_untap_price import CAPABILITY as UNTAP_COST_CAPABILITY, selected_untap_choice
    if selected_untap_choice(ability) is not None:
        additional.append(UNTAP_COST_CAPABILITY)
    from ..granted_activation_model import GrantingAttachmentPaymentKind, SOURCE_EQUIPMENT_UNATTACH_CAPABILITY
    if (ability.granting_attachment_payment is not None
            and ability.granting_attachment_payment.kind is GrantingAttachmentPaymentKind.UNATTACH_SOURCE):
        additional.append(SOURCE_EQUIPMENT_UNATTACH_CAPABILITY)
    from ..rules.forage import FORAGE_ACTIVATION_CAPABILITY, has_forage_cost

    if has_forage_cost(ability):
        additional.append(FORAGE_ACTIVATION_CAPABILITY)
    from ..rules.chosen_color_draw_price import CAPABILITY as CHOSEN_COLOR_DRAW_CAPABILITY, chosen_color_draw_text

    if chosen_color_draw_text(ability.cost_text, ability.effect_text):
        additional.append(CHOSEN_COLOR_DRAW_CAPABILITY)
    from ..rules.activation.commander_identity_life import ACTIVATION_COMMANDER_LIFE_CAPABILITY, uses_commander_identity_life

    if uses_commander_identity_life(ability) and ability.compiled_cost:
        additional.append(ACTIVATION_COMMANDER_LIFE_CAPABILITY)
    if ability.fractional_life_payment is not None and ability.compiled_cost:
        from ..fractional_life_payment_model import FRACTIONAL_LIFE_PAYMENT_CAPABILITY
        additional.append(FRACTIONAL_LIFE_PAYMENT_CAPABILITY)
    if ability.loyalty_x:
        from ..rules.linked_loyalty_exile_model import LOYALTY_X_CAPABILITY

        additional.append(LOYALTY_X_CAPABILITY)
    if ability.variable_colored_reveal_price is not None:
        from ..colored_hand_reveal_model import VARIABLE_COLORED_REVEAL_CAPABILITY

        additional.append(VARIABLE_COLORED_REVEAL_CAPABILITY)
    if ability.ability_local_mana_reduction is not None:
        additional.extend(ability_local_mana_reduction_capabilities(ability.ability_local_mana_reduction, ability.zones[0]))
    if ability.forecast:
        from ..forecast_model import FORECAST_CAPABILITY
        additional.append(FORECAST_CAPABILITY)
    from ..rules.activation.public_state_conditions import activation_public_state_dependencies
    additional.extend(activation_public_state_dependencies(ability.activation_conditions))
    if ability.builtin_semantic_key == 'builtin:equip' and (
        ability.life_payment or ability.energy_payment or ability.choices
        or ability.source_counter_removal_cost is not None
    ):
        from ..rules.attachment_actions import FIXED_NONMANA_EQUIP_CAPABILITY
        additional.append(FIXED_NONMANA_EQUIP_CAPABILITY)
    if ability.boast or any(c.kind is ActivationConditionKind.SOURCE_ATTACKED_THIS_TURN for c in ability.activation_conditions):additional.append(BOAST_CAPABILITY)
    from ..rules.selected_counter_costs import SELECTED_COUNTER_COST_CAPABILITIES
    additional.extend(
        SELECTED_COUNTER_COST_CAPABILITIES[choice.kind]
        for choice in ability.choices
        if choice.kind in SELECTED_COUNTER_COST_CAPABILITIES
    )
    from ..rules.announced_subtype_sacrifice import announced_subtype_sacrifice_capabilities

    additional.extend(announced_subtype_sacrifice_capabilities(ability))
    from ..rules.announced_artifact_sacrifice_return import ARTIFACT_SACRIFICE_X_CAPABILITY, has_announced_artifact_sacrifice

    if has_announced_artifact_sacrifice(ability):
        additional.extend((ARTIFACT_SACRIFICE_X_CAPABILITY, "target.revalidate_resolution"))
    from ..rules.announced_hand_discard import ANNOUNCED_HAND_DISCARD_CAPABILITY, announced_hand_discard_choice
    if announced_hand_discard_choice(ability) is not None:
        additional.append(ANNOUNCED_HAND_DISCARD_CAPABILITY)
    if ability.announced_x_symbols is not None:
        from ..activation_x import DESERT_COPY_COST, activation_x_capabilities, has_controlled_land_return_x_price
        from ..activation_x import ARTIFACT_TAP_X_CAPABILITY, announced_artifact_tap_choice
        from ..rules.announced_artifact_copy import paid_graveyard_copy_ability
        selected_tap = announced_artifact_tap_choice(ability)
        if selected_tap:
            additional.append(ARTIFACT_TAP_X_CAPABILITY)
        additional.extend(activation_x_capabilities(symbols=ability.announced_x_symbols,
            sacrifice_source=ability.sacrifice_source,
            discard_cards=bool(ability.choices) and ability.cost_text != DESERT_COPY_COST
            and not selected_tap and not ability.mana_cost_options
            and not has_controlled_land_return_x_price(ability) and not paid_graveyard_copy_ability(ability),
            discard_source=ability.discard_source,
            exile_source=ability.exile_source))
    if ability.waterbend is not None:
        from ..waterbend import WATERBEND_CAPABILITY
        additional.append(WATERBEND_CAPABILITY)
    if ability.energy_payment:
        additional.append('activation.energy.fixed_payment')
    if ability.announced_energy_reanimation:
        from ..rules.announced_energy_reanimation import CAPABILITY as ENERGY_REANIMATION_CAPABILITY
        additional.append(ENERGY_REANIMATION_CAPABILITY)
    if ability.random_discard_payment:
        additional.append('activation.random_discard.fixed')
    if ability.power_up is not None:additional.append(POWER_UP_CAPABILITY)
    if ability.source_counter_removal_cost is not None:
        from ..rules.activation.source_counter_choices import ANY_SOURCE_COUNTER_COST_CAPABILITY
        from ..rules.activation_counter_cost import ANNOUNCED_NAMED_COUNTER_CAPABILITY, announced_named_counter_cost

        if announced_named_counter_cost(ability) is not None:
            additional.append(ANNOUNCED_NAMED_COUNTER_CAPABILITY)
        else:
            additional.append(ANY_SOURCE_COUNTER_COST_CAPABILITY if ability.source_counter_removal_cost.schema_version == 2
                              else "activation.source_counter_removal.fixed")
    if ability.loyalty_delta is not None and ability.loyalty_delta > 0:
        additional.append("activation.loyalty.positive_counter_cost")
    additional.extend(_activation_limit_capabilities(ability))
    additional.extend(_activation_condition_capabilities(ability))
    additional.extend(_trailing_source_cost_capabilities(ability))
    return tuple(dict.fromkeys(additional))


def activated_ability_cost(
    ability: ActivatedAbility, *, public_timing: PublicActivationTiming | None = None,
) -> dict[str, Any]:
    """Serialize the compiler-facing cost facts for one activated ability."""

    result = {
        "text": ability.cost_text,
        "mana": dict(ability.mana),
        "complex_symbols": list(ability.complex_symbols),
        "tap_source": ability.tap_source,
        "untap_source": ability.untap_source,
        "discard_source": ability.discard_source,
        "sacrifice_source": ability.sacrifice_source,
        "exile_source": ability.exile_source,
        "life_payment": ability.life_payment,
        "energy_payment": ability.energy_payment,
        "loyalty_delta": ability.loyalty_delta,
        "source_counter_removal_cost": (
            None
            if ability.source_counter_removal_cost is None
            else ability.source_counter_removal_cost.to_dict()
        ),
        "choices": [choice.compact() for choice in ability.choices],
        "uncompiled_costs": list(ability.uncompiled_costs),
    }
    if ability.granting_attachment_payment is not None:
        from ..granted_activation_model import GRANTING_ATTACHMENT_PAYMENT_FIELD
        result[GRANTING_ATTACHMENT_PAYMENT_FIELD] = ability.granting_attachment_payment.to_dict()
    if ability.linked_exile_mana_value:
        result["linked_exile_mana_value"] = True
    if ability.announced_x_symbols is not None:result['announced_x_symbols']=ability.announced_x_symbols
    if ability.announced_x_minimum:result['announced_x_minimum']=ability.announced_x_minimum
    if ability.loyalty_x:
        result["loyalty_x"] = True
    from ..rules.activation.commander_identity_life import ACTIVATION_COMMANDER_LIFE_FIELD, uses_commander_identity_life

    if uses_commander_identity_life(ability) and ability.compiled_cost:
        result[ACTIVATION_COMMANDER_LIFE_FIELD] = 1
    if ability.fractional_life_payment is not None and ability.compiled_cost:
        from ..activated_ability_descriptor import FRACTIONAL_LIFE_PAYMENT_FIELD
        result[FRACTIONAL_LIFE_PAYMENT_FIELD] = ability.fractional_life_payment.to_dict()

    if ability.announced_energy_reanimation:
        result["announced_energy_reanimation"] = True
    if ability.variable_colored_reveal_price is not None:
        from ..colored_hand_reveal_model import VARIABLE_COLORED_REVEAL_PRICE_FIELD

        result[VARIABLE_COLORED_REVEAL_PRICE_FIELD] = ability.variable_colored_reveal_price.to_dict()
    if ability.ability_local_mana_reduction is not None:
        result[ABILITY_LOCAL_MANA_REDUCTION_FIELD] = ability.ability_local_mana_reduction.to_dict()
    if ability.boast:result['boast']=True
    if ability.waterbend is not None:result['waterbend']=ability.waterbend.to_dict()
    if ability.mana_cost_options:
        result["mana_cost_options"] = [
            option.to_dict() for option in ability.mana_cost_options
        ]
    if ability.activation_limit is not None:
        result["activation_limit"] = ability.activation_limit.value
    if ability.power_up is not None:result['power_up']=ability.power_up.to_dict()
    if ability.random_discard_payment:result['random_discard_payment']=ability.random_discard_payment
    if ability.source_library_bottom:
        result[SOURCE_LIBRARY_BOTTOM_FIELD] = True
    if ability.source_hand_return:
        result[SOURCE_HAND_RETURN_FIELD] = True
    if ability.exert_source:
        result["exert_source"] = True
    if ability.discard_hand:
        result["discard_hand"] = True
    if ability.exile_library_top:
        result[TOP_LIBRARY_EXILE_FIELD] = True
    if ability.mill_library_cost:
        result['mill_library_cost'] = ability.mill_library_cost
    if ability.source_counter_placement_cost is not None:
        result[SOURCE_COUNTER_PLACEMENT_FIELD] = ability.source_counter_placement_cost.to_dict()
    if ability.crew_threshold is not None:
        result["crew"] = ability.crew_threshold
    if ability.saddle_threshold is not None:
        result["saddle"] = ability.saddle_threshold
    from ..rules.chosen_color_draw_price import FIELD as CHOSEN_COLOR_DRAW_PAYMENT, chosen_color_draw_text

    if chosen_color_draw_text(ability.cost_text, ability.effect_text):
        result[CHOSEN_COLOR_DRAW_PAYMENT] = 1
    if public_timing is not None:
        result[PUBLIC_ACTIVATION_FIELD] = public_activation_descriptor(public_timing)
    return result


_TAP_ONLY_COST = {
    "text": "{T}",
    "mana": {key: 0 for key in ("B", "C", "G", "GENERIC", "R", "U", "W")},
    "complex_symbols": [],
    "tap_source": True,
    "untap_source": False,
    "discard_source": False,
    "sacrifice_source": False,
    "exile_source": False,
    "life_payment": 0,
    "energy_payment": 0,
    "loyalty_delta": None,
    "source_counter_removal_cost": None,
    "choices": [],
    "uncompiled_costs": [],
}


def one_generic_activation_price_is_closed(cost: Mapping | None) -> bool:
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    expected = {**_TAP_ONLY_COST, "text": "{1}", "tap_source": False,
                "mana": {**_TAP_ONLY_COST["mana"], "GENERIC": 1}}
    return isinstance(cost, Mapping) and stable_json(thaw_value(cost)) == stable_json(expected)


def reversal_price_is_closed(cost: Mapping | None) -> bool:
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    expected = {**_TAP_ONLY_COST, "text": "{T}, Exile this artifact", "exile_source": True}
    return isinstance(cost, Mapping) and stable_json(thaw_value(cost)) == stable_json(expected)


def plain_tap_activation_price_is_closed(cost: Mapping | None) -> bool:
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    return (
        isinstance(cost, Mapping)
        and cost.get("tap_source") is True
        and stable_json(thaw_value(cost)) == stable_json(_TAP_ONLY_COST)
    )


__all__ = [
    "activated_ability_cost",
    "activated_ability_cost_capabilities",
    "plain_tap_activation_price_is_closed",
]
