from __future__ import annotations

"""Closed ordinary activation X and fixed numeric-result projection."""

from dataclasses import replace
from . import regex_working_set as re

from ..activation_x import (
    ARTIFACT_TAP_X_COST, ARTIFACT_TAP_X_RESULT,
    CONTROLLED_LAND_RETURN_X_COST, activation_x_hybrid_sacrifice_options,
    activation_x_symbols, activation_x_origin_is_supported,
    has_controlled_land_return_x_price, validate_activation_x_selected_cost,
)
from ..activation_x_discard import activation_x_discard_count
from ..rules.announced_subtype_sacrifice import (
    ANNOUNCED_SUBTYPE_SACRIFICE_KIND, announced_subtype_sacrifice_choice,
    announced_subtype_sacrifice_predicate, announced_subtype_stats_match, printed_announced_subtype_price,
)
from ..rules.announced_hand_discard import (
    ANNOUNCED_HAND_DISCARD_KIND, announced_hand_discard_choice, announced_hand_discard_predicate,
)
from .declared_effect_amounts import declared_effect_amount_template

_ANNOUNCED_HAND_DISCARD_BODY = (
    "exile the top x cards of target opponent's library. "
    "you may play lands and cast spells from among cards exiled this way without paying their mana costs."
)
_ANNOUNCED_HAND_DISCARD_PRICE = re.compile(r"(?:\{(?:[1-9]\d*|[WUBRGC])\})+, Discard X cards")


def _announced_hand_discard_body(text):
    return " ".join(text.split()).casefold().replace("’", "'") == _ANNOUNCED_HAND_DISCARD_BODY


def _announced_hand_discard_cost(ability):
    if (not _announced_hand_discard_body(ability.effect_text)
            or not _ANNOUNCED_HAND_DISCARD_PRICE.fullmatch(" ".join(ability.cost_text.split()))
            or len(ability.uncompiled_costs) != 1 or ability.choices):
        return None
    from ..activation_cost_choice import CostChoice
    from ..replacement.immutable import FrozenMap

    choice = CostChoice(ANNOUNCED_HAND_DISCARD_KIND, count=0, zone="hand",
                        predicate=FrozenMap(announced_hand_discard_predicate().to_dict()))
    try:
        return replace(ability, choices=(choice,), uncompiled_costs=())
    except ValueError:
        return None


def _announced_subtype_cost(ability):
    if len(ability.uncompiled_costs) != 1 or ability.choices:
        return None
    printed = printed_announced_subtype_price(ability.cost_text)
    if printed is None or not announced_subtype_stats_match(ability, printed[1]):
        return None
    from ..activation_cost_choice import CostChoice
    from ..replacement.immutable import FrozenMap

    _mana, subtype = printed
    choice = CostChoice(
        ANNOUNCED_SUBTYPE_SACRIFICE_KIND, count=0,
        predicate=FrozenMap(announced_subtype_sacrifice_predicate(subtype).to_dict()),
    )
    try:
        return replace(ability, choices=(choice,), uncompiled_costs=())
    except ValueError:
        return None


def _announced_x_hybrid_sacrifice_cost(ability):
    options = activation_x_hybrid_sacrifice_options(ability.cost_text, ability.mana)
    if not options or not ability.sorcery_speed:
        return None
    body = ability.effect_text.casefold()
    if body != ("search your library for a creature card with mana value x or less, "
                "put it onto the battlefield, then shuffle. activate only as a sorcery."):
        return None
    from .activated_zone_change_costs import fixed_activated_zone_change_cost

    typed = fixed_activated_zone_change_cost(ability)
    try:
        return replace(typed, complex_symbols=(), mana_cost_options=options, announced_x_symbols=1)
    except ValueError:
        return None


def announced_x_activation_cost(ability):
    from ..native_rules import native
    from ..rules.announced_artifact_copy import paid_graveyard_copy_choice

    from ..activation_x import DESERT_COPY_COST
    if ability.cost_text == DESERT_COPY_COST and ability.sorcery_speed and ability.complex_symbols == ("X",):
        from .activated_zone_change_costs import fixed_activated_zone_change_cost
        from .graveyard_exile_token_templates import DESERT_COPY_BODY

        if ability.effect_text != DESERT_COPY_BODY + " Activate only as a sorcery.":
            return ability
        typed = fixed_activated_zone_change_cost(ability)
        try:
            return replace(typed, complex_symbols=(), announced_x_symbols=1)
        except ValueError:
            return ability
    if ability.cost_text == ARTIFACT_TAP_X_COST:
        from ..activation_cost_choice import ANNOUNCED_ARTIFACT_TAP_KIND, CostChoice

        if (ability.effect_text != ARTIFACT_TAP_X_RESULT or ability.choices
                or tuple(ability.complex_symbols) != ("X",)
                or tuple(ability.uncompiled_costs) != ("Tap X untapped artifacts you control",)):
            return ability
        choice = CostChoice(ANNOUNCED_ARTIFACT_TAP_KIND, count=0, card_type="artifact", another=True)
        try:
            return replace(ability, choices=(choice,), uncompiled_costs=(), complex_symbols=(), announced_x_symbols=1)
        except ValueError:
            return ability
    if (native.is_graveyard_artifact_copy_price(ability.cost_text)
            and native.is_paid_graveyard_artifact_copy_result(ability.effect_text)):
        return replace(ability, choices=(paid_graveyard_copy_choice(),), uncompiled_costs=(),
                       complex_symbols=(), announced_x_symbols=1)
    from .named_counter_bounce import specialize_named_counter_bounce

    if named_counter := specialize_named_counter_bounce(ability):
        return named_counter
    if hybrid := _announced_x_hybrid_sacrifice_cost(ability):
        return hybrid
    if subtype_choice := _announced_subtype_cost(ability):
        return subtype_choice
    if "Sacrifice X artifacts" in ability.cost_text:
        from .announced_artifact_sacrifice_return import specialize_announced_artifact_sacrifice

        return specialize_announced_artifact_sacrifice(ability)
    if hand_discard := _announced_hand_discard_cost(ability):
        return hand_discard
    if "Reveal X " in ability.cost_text:
        from .variable_colored_reveal_price import specialize_variable_colored_reveal_price

        return specialize_variable_colored_reveal_price(ability)
    if ability.announced_x_symbols is not None:
        return ability
    if ability.cost_text == CONTROLLED_LAND_RETURN_X_COST:
        from .activated_zone_change_costs import fixed_activated_zone_change_cost

        ability = fixed_activated_zone_change_cost(ability)
    if ability.cost_text.startswith("Pay X {E},"):
        from .announced_energy_reanimation import specialize_energy_reanimation_price
        return specialize_energy_reanimation_price(ability)
    symbols = activation_x_symbols(ability.cost_text, allow_source_sacrifice=True, allow_fixed_discard=True,
        allow_source_discard=ability.discard_source is True,
        allow_controlled_land_return=has_controlled_land_return_x_price(ability),
        allow_source_exile=ability.exile_source is True)
    if symbols is not None and activation_x_discard_count(ability.cost_text) is not None:
        from .activated_zone_change_costs import fixed_activated_zone_change_cost
        printed_cost = ability.cost_text
        if activation_x_discard_count(printed_cost) == 1:
            ability = replace(ability, cost_text=printed_cost.rpartition(', Discard ')[0]+', Discard a card')
        ability = replace(fixed_activated_zone_change_cost(ability), cost_text=printed_cost)
    try:
        validate_activation_x_selected_cost(ability)
    except ValueError:
        return ability
    from ..rules.announced_ability_copies import announced_ability_copy_body
    positive = ability.cost_text == "{X}{X}, {T}" and announced_ability_copy_body(ability.effect_text)
    from ..activation_x import positive_source_animation
    positive = positive or (ability.cost_text == "{X}{G}" and positive_source_animation(ability.effect_text))
    if (symbols is None or not activation_x_origin_is_supported(ability) or ability.mana_ability
            or set(ability.complex_symbols) != {'X'} or ability.uncompiled_costs
            or ability.mana_cost_options or ability.waterbend is not None
            or not positive and re.search(r"\bX (?:is|can't|cannot)\b|\bwhere X\b|\bspend only\b", ability.effect_text, re.I)):
        return ability
    return replace(ability, complex_symbols=(), announced_x_symbols=symbols, announced_x_minimum=int(positive))


def announced_x_activation_effect(ability, *, source_name, compile_fixed, text):
    if not ability.chooses_activation_x:
        return None
    from .fixed_top_order_templates import announced_top_order_template

    if order := announced_top_order_template(ability, text):
        return order
    from .announced_artifact_sacrifice_return import announced_artifact_sacrifice_return_template

    if artifact_return := announced_artifact_sacrifice_return_template(ability, text):
        return artifact_return
    from .graveyard_exile_token_templates import announced_desert_copy_template

    if desert := announced_desert_copy_template(ability, text):
        return desert
    from ..semantic_runtime.announced_unblockable_power import announced_unblockable_power2_template
    from ..semantic_runtime.damage_and_controller_draw_x import damage_and_draw_x_template

    if unblockable := announced_unblockable_power2_template(text):
        return unblockable
    if dmg_draw := damage_and_draw_x_template(text, source_name=source_name):
        return dmg_draw
    if announced_subtype_sacrifice_choice(ability) is not None:
        from .temporary_target_interactions import temporary_target_interaction_effect_template
        interaction = temporary_target_interaction_effect_template(text.replace("−", "-"))
        return interaction.compiled() if interaction is not None else None
    if announced_hand_discard_choice(ability) is not None:
        from ..discover_model import QUALIFIED_SCAN_TARGET
        from ..fixed_top_exile import ANNOUNCED_OPPONENT_FREE_PLAY_MECHANIC, announced_opponent_free_play_effect

        if _announced_hand_discard_body(text):
            return ("announced-opponent-top-resolving-free-play-v1", (announced_opponent_free_play_effect(),),
                    dict(QUALIFIED_SCAN_TARGET), (ANNOUNCED_OPPONENT_FREE_PLAY_MECHANIC, "cr-115-targets"))
        return None
    if ability.announced_x_minimum:
        from ..activation_x import positive_source_animation, positive_animation_effect
        if ability.cost_text == "{X}{G}" and positive_source_animation(text):
            from ..resolution_characteristic_model import PERMANENT_CHARACTERISTIC_MECHANIC
            return ("fixed-resolution-characteristics-derived-base-v1",
                    (positive_animation_effect(),), None,
                    ("cr-611-continuous-effects", PERMANENT_CHARACTERISTIC_MECHANIC))
        from ..rules.announced_ability_copies import announced_ability_copy_body, copy_effect, target_schema
        if announced_ability_copy_body(text):
            return "announced-controlled-ability-copies-v1", (copy_effect(),), target_schema(), ("cr-115-targets",)
        return None
    if ability.variable_colored_reveal_price is not None:
        from .counter_templates import targeted_controller_payment_template

        payment = targeted_controller_payment_template(text, cast_x_available=True, source_name=source_name)
        if payment is not None and payment.payment.uses_cast_x:
            return payment.compiled()
    from .creature_subtype_set_templates import paid_controller_subtype_set_template

    if subtype_set := paid_controller_subtype_set_template(ability, text):
        return subtype_set
    from .announced_mana_value_target import announced_activation_mana_value_target_template

    if target := announced_activation_mana_value_target_template(ability, text):
        return target
    from ..rules.announced_x_decayed_counters import announced_x_decayed_counters_template

    if decayed := announced_x_decayed_counters_template(ability, text):
        return decayed
    from .variable_library_selection_templates import variable_up_to_two_hand_selection_template

    selection = variable_up_to_two_hand_selection_template(
        text, source_name=source_name, cast_x_available=True, forbid_public_x=True,
    )
    if selection is not None:
        return selection
    return declared_effect_amount_template(text, source_name=source_name,
        compile_fixed=compile_fixed, cast_x_available=True, forbid_public_x=True)
