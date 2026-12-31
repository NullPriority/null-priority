"""Use paid creature facts only in already-owned nonmana result slots."""
from collections.abc import Mapping
from dataclasses import replace

from ..activation_condition_model import PublicActivationTiming
from ..activation_paid_characteristic_model import (
    ACTIVATION_PAID_STAT_MECHANIC,
)
from ..rules.activation.paid_characteristic_price import (
    activation_creature_sacrifice_choice, source_sacrifice_power_price_is_closed, source_tap_sacrifice_price_is_closed,
)
from ..rules.activation.paid_characteristic_results import (
    SOURCE_SACRIFICE_POWER_LIFE_MECHANIC, SOURCE_SACRIFICE_POWER_LIFE_TEMPLATE,
    source_sacrifice_power_life_capabilities, source_sacrifice_power_life_effect,
    SACRIFICED_SOURCE_COUNTER_TOKEN_MECHANIC, sacrificed_source_counter_token_capabilities,
    sacrificed_source_counter_token_effect,
)
from ..scalar_effect_amount_model import (
    PAID_SACRIFICE_STAT_MECHANIC, ScalarAmountOrigin, ScalarEffectAmountSpec, SCALAR_AMOUNT_KIND, SCALAR_AMOUNT_MECHANIC,
)
from ..rules.selected_untap_price import selected_untap_win_template
from . import regex_working_set as re
from .activated_costs import activated_ability_cost
from .dependency_gate import DependencyGate, explicit_capabilities_gate
from ..rules.commander_return_choice import (
    COMMANDER_RETURN_CAPABILITY, COMMANDER_RETURN_FIELD, COMMANDER_RETURN_MECHANIC,
    commander_return_effect, commander_return_node_capabilities, commander_return_price_is_closed,
)
from .paid_sacrifice_amount_templates import _paid_sacrifice_stat_template
from .loot_transform_graveyard_templates import loot_transform_and_graveyard_cast_gate, loot_transform_or_graveyard_cast
from .void_counter_play_templates import void_counter_play_activation_gate, void_counter_play_activation_result
from .silver_exile_loyalty_templates import silver_loyalty_activation_gate, silver_loyalty_activation_result
from .controller_top_exile_activation import controller_top_exile_activation, controller_top_exile_activation_gate
from .loyalty_spell_results import fixed_loyalty_spell_result, fixed_loyalty_spell_result_gate


def fixed_loyalty_discard_round_result(ability, text, *, public_timing):
    from ..rules.repeated_apnap_payment import (
        FIXED_DISCARD_MECHANIC, fixed_discard_round_effect, is_plain_loyalty_removal,
    )
    from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number

    normalized = " ".join(text.casefold().replace("’", "'").split())
    match = re.fullmatch(
        r"each opponent may discard a card\. if they don't, they lose (?P<loss>[1-9][0-9]*) life\. "
        rf"repeat this process (?P<repeats>{FIXED_COUNT_PATTERN}) more times?\.",
        normalized,
    )
    if (match is None or ability.zones != ("battlefield",) or ability.mana_ability
            or not is_plain_loyalty_removal(activated_ability_cost(ability, public_timing=public_timing))):
        return None
    try:
        effect = fixed_discard_round_effect(int(match["loss"]), 1 + fixed_number(match["repeats"]))
    except ValueError:
        return None
    return ("loyalty-fixed-discard-apnap-payment-v1", (effect,), None, (FIXED_DISCARD_MECHANIC,))


def _copy_activation_result(ability, *, source_name, text, public_timing):
    from ..rules import artifact_model_activation as model
    if mode := model.kind(ability):
        return ("artifact-model-v1", (model.instruction(mode),), model.schema(mode), ("fixed-token-copy",))
    from ..native_rules import native
    from ..rules.linked_graveyard_mana import linked_graveyard_count_effect, linked_graveyard_count_schema

    if (public_timing is None and ability.zones == ("battlefield",)
            and native.is_linked_graveyard_count_producer(ability.cost_text, ability.effect_text)):
        return ("linked-graveyard-exile-activation-v1", (linked_graveyard_count_effect(),),
                linked_graveyard_count_schema(),
                ("exile", "fixed-public-zone-move", "cr-115-targets", "fixed-homogeneous-target-set"))
    from ..rules.announced_artifact_copy import (
        PAID_GRAVEYARD_COPY_TEMPLATE, paid_graveyard_copy_ability, paid_graveyard_copy_effect,
    )

    if paid_graveyard_copy_ability(ability):
        return PAID_GRAVEYARD_COPY_TEMPLATE, (paid_graveyard_copy_effect(),), None, ("fixed-token-copy",)
    from .graveyard_exile_copy import graveyard_exile_self_copy_template
    from .land_self_copy import land_self_copy_template
    from .persistent_public_copy import controlled_artifact_copy_activation_template
    from .temporary_self_copy_templates import (
        announced_artifact_self_copy_template, announced_graveyard_self_copy_template, linked_exile_self_copy_template,
        temporary_graveyard_self_copy_template,
    )

    return (land_self_copy_template(ability, source_name=source_name, text=text, public_timing=public_timing)
        or announced_artifact_self_copy_template(ability, source_name=source_name, text=text, public_timing=public_timing)
        or announced_graveyard_self_copy_template(ability, source_name=source_name, text=text, public_timing=public_timing)
        or temporary_graveyard_self_copy_template(ability, text=text, public_timing=public_timing)
        or graveyard_exile_self_copy_template(ability, source_name=source_name, text=text, public_timing=public_timing)
        or linked_exile_self_copy_template(ability, source_name=source_name, text=text, public_timing=public_timing)
        or controlled_artifact_copy_activation_template(ability, text, public_timing=public_timing)
    )


def _controlled_attachment_activation_result(ability, text, *, public_timing):
    from ..rules.attachment_actions import controlled_attachment_pair_effect
    from ..rules.attachment_action_capability_shapes import (
        controlled_attachment_pair_activation_matches, controlled_attachment_pair_target_schema,
    )
    from ..rules.equipment_unattach_protection import equipment_unattach_protection_activation

    if removal := equipment_unattach_protection_activation(ability, text, public_timing=public_timing):
        return removal
    if (" ".join(text.split()).casefold() != "attach target aura or equipment you control to target creature you control."
            or public_timing is not None or not controlled_attachment_pair_activation_matches(ability)):
        return None
    return (
        "controlled-aura-or-equipment-attachment-v1", (controlled_attachment_pair_effect(),),
        controlled_attachment_pair_target_schema(), ("cr-701-3-attach", "cr-115-targets"),
    )


def _selected_graveyards_draw_activation_result(ability, text, *, public_timing):
    from ..native_rules import native
    from ..rules.public_zone_move_capability_shapes import (
        SELECTED_GRAVEYARDS_DRAW_MECHANIC, SELECTED_GRAVEYARDS_DRAW_TEMPLATE, selected_graveyards_draw_cost_is_closed,
        selected_graveyards_draw_effects, selected_graveyards_draw_target_schema,
    )

    if (public_timing is None and ability.zones == ("battlefield",) and not ability.mana_ability
            and not ability.sorcery_speed and not ability.activation_conditions and ability.activation_limit is None
            and native.GraveyardReturnChoiceCompiler.selected_player_graveyards_exile_and_draw_text(" ".join(text.split()))
            and selected_graveyards_draw_cost_is_closed(activated_ability_cost(ability))):
        return (SELECTED_GRAVEYARDS_DRAW_TEMPLATE, selected_graveyards_draw_effects(), selected_graveyards_draw_target_schema(),
                (SELECTED_GRAVEYARDS_DRAW_MECHANIC, "cr-115-targets", "cr-121-drawing-a-card"))
    return None


def _paid_toughness_food_activation_result(ability, text, *, public_timing):
    from ..native_rules import native
    from ..rules.activation.paid_characteristic_results import (
        PAID_TOUGHNESS_FOOD_MECHANIC, PAID_TOUGHNESS_FOOD_TEMPLATE, paid_toughness_food_cost_is_closed,
        paid_toughness_food_effect,
    )
    from .oracle_source_text import without_parenthetical_reminder

    material = " ".join(without_parenthetical_reminder(text).replace("’", "'").split())
    if (public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None
            or not native.ScalarEffectAmountCompiler.paid_creature_toughness_food_text(material)
            or not paid_toughness_food_cost_is_closed(activated_ability_cost(ability))):
        return None
    return (PAID_TOUGHNESS_FOOD_TEMPLATE, (paid_toughness_food_effect(),), None,
            (PAID_TOUGHNESS_FOOD_MECHANIC, ACTIVATION_PAID_STAT_MECHANIC, SCALAR_AMOUNT_MECHANIC, "cr-111-tokens"))


def _early_activation_result(ability, text, *, source_name, public_timing):
    from .source_blocked_combat import must_block_source_activation
    from .owned_graveyard_turn_play import activated_owned_graveyard_turn_play_template
    from .commander_entry_counter_riders import commander_entry_counter_activation
    from .experience_results import experience_defined_token_activation, experience_watched_death_activation

    from .tap_mill_turn_play import tap_mill_play_template

    if paid_food := _paid_toughness_food_activation_result(ability, text, public_timing=public_timing):
        return paid_food
    if must_block := must_block_source_activation(ability, text, source_name=source_name, public_timing=public_timing):
        return must_block
    if selected_graveyards := _selected_graveyards_draw_activation_result(ability, text, public_timing=public_timing):
        return selected_graveyards
    if mill := tap_mill_play_template(ability, text, public_timing=public_timing):
        return mill
    if graveyard := activated_owned_graveyard_turn_play_template(ability, text, public_timing=public_timing):
        return graveyard
    if commander_counters := commander_entry_counter_activation(ability, text, public_timing=public_timing):
        return commander_counters
    if experience_token := experience_defined_token_activation(ability, text, public_timing=public_timing):
        return experience_token
    if experience_death := experience_watched_death_activation(ability, text, source_name=source_name,
                                                               public_timing=public_timing):
        return experience_death
    if public_timing is None and ability.boast:
        from .fixed_library_selection_templates import target_player_private_top_search_template

        if private_top := target_player_private_top_search_template(text):
            return private_top
    from ..rules.matching_discard_counter import EFFECT, MECHANIC, TARGET, cost_matches

    if public_timing is None and cost_matches(ability):
        return "matching-discard-spell-counter-v1", (EFFECT,), TARGET, (MECHANIC, "cr-115-targets")
    from ..rules.named_card_copy import PRINTED as NAMED_COPY, REMINDER, instruction as named_copy_instruction

    printed = " ".join(text.casefold().replace("’", "'").split())
    if (public_timing is None and ability.zones == ("battlefield",) and ability.cost_text == "{T}"
            and not ability.mana_ability and printed.removesuffix(REMINDER) == NAMED_COPY):
        return "distinct-named-card-outside-paid-cast-v1", (named_copy_instruction(),), None, ()
    return None


def _linked_death_exile_entry_result(ability, text, *, source_name, public_timing):
    if "put target creature card exiled with " in text.casefold() and source_name:
        from ..rules.linked_death_exile_life import (
            DEATH_EXILE_RETURN_MECHANIC, death_exile_return_effect, death_exile_return_node_capabilities,
            linked_death_exile_pair,
        )
        from ..rules.linked_exile_copy import linked_exile_copy_target_schema
        from ..rules.source_references import SourceReferenceSpec

        body = re.fullmatch(
            r"Put target creature card exiled with (?P<source>.+?) onto the battlefield tapped "
            r"under your control with two additional \+1/\+1 counters on it\.",
            " ".join(text.split()), re.IGNORECASE,
        )
        if (body and SourceReferenceSpec(source_name).matches(body["source"]) and public_timing is None
                and ability.zones == ("battlefield",) and not ability.mana_ability and not ability.sorcery_speed
                and not ability.activation_conditions):
            pair = linked_death_exile_pair(source_name)
            effects = (death_exile_return_effect(pair),)
            targets = linked_exile_copy_target_schema(pair)
            if death_exile_return_node_capabilities(effects, targets, activated_ability_cost(ability)):
                return "linked-death-exile-entry-v1", effects, targets, (DEATH_EXILE_RETURN_MECHANIC, "cr-115-targets")
    return None


def _paid_artifact_search_activation_result(ability, text, *, public_timing):
    normalized = text.casefold().replace("’", "'")
    if normalized.startswith("search your library for ") or "artifact's mana value" in normalized:
        from ..rules.paid_artifact_library_search import paid_artifact_library_search_template

        if paid_search := paid_artifact_library_search_template(
            ability, text, public_timing=public_timing, cost=activated_ability_cost(ability, public_timing=public_timing),
        ):
            return paid_search
    return None


def _compile_loyalty_and_commander_activation(ability, text, *, source_name, public_timing):
    from ..rules.loyalty_permission_programs import (
        ADDITIONAL_USE_MECHANIC, ADDITIONAL_USE_TEXT, additional_loyalty_effect, additional_loyalty_node_capabilities,
    )

    if " ".join(text.split()).casefold() == ADDITIONAL_USE_TEXT.casefold():
        effects = (additional_loyalty_effect(),)
        mechanics = (ADDITIONAL_USE_MECHANIC,)
        if additional_loyalty_node_capabilities(
            effects=effects, target_schema=None, active_zone="battlefield" if ability.zones == ("battlefield",) else None,
            cost_schema=activated_ability_cost(ability, public_timing=public_timing), mechanics=mechanics,
        ):
            return "additional-planeswalker-loyalty-use-v1", effects, None, mechanics
    if loyalty := fixed_loyalty_spell_result(ability, source_name=source_name, text=text, public_timing=public_timing):
        return loyalty
    from ..rules.commander_lifelink import commander_lifelink_activation_matches, commander_lifelink_instruction
    from ..rules.temporary_ability_grant import TEMPORARY_QUOTED_GRANT_MECHANIC
    from ..paid_activation_card_types import (
        DEPENDENCY_MECHANICS, MECHANIC, RESULT_TEXT, TEMPLATE, exact_paid_type_price, paid_type_instruction,
    )
    from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC

    if text.strip() == RESULT_TEXT and exact_paid_type_price(activated_ability_cost(ability, public_timing=public_timing)):
        return TEMPLATE, (paid_type_instruction(),), None, (
            MECHANIC, RESOLUTION_CONDITION_MECHANIC, *DEPENDENCY_MECHANICS,
        )

    from .loyalty_damage_templates import (
        grouped_controlled_tap_loyalty_template, loyalty_damage_activation_template, loyalty_surveil_or_stun_template,
    )

    if grouped_tap := grouped_controlled_tap_loyalty_template(ability, text, public_timing=public_timing):
        return grouped_tap
    if loyalty_result := loyalty_surveil_or_stun_template(ability, text, public_timing=public_timing):
        return loyalty_result
    from ..rules.liliana_heretical_healer import liliana_minus_x_template
    if liliana := liliana_minus_x_template(ability, text):
        return liliana

    if damage := loyalty_damage_activation_template(ability, text, source_name=source_name, public_timing=public_timing):
        return damage
    from ..rules.enchantment_loyalty_results import enchantment_loyalty_template
    if result := enchantment_loyalty_template(ability, text):
        return result

    if public_timing is None and ability.zones == ("battlefield",) and not ability.mana_ability:
        from ..rules.next_personal_turn_protection import (
            ACTIVATED_PROTECTION_MECHANIC, ACTIVATED_PROTECTION_TEMPLATE, activated_protection_effect,
        )

        if text.strip().casefold() == "you gain protection from everything until your next turn.":
            return ACTIVATED_PROTECTION_TEMPLATE, (activated_protection_effect(),), None, (ACTIVATED_PROTECTION_MECHANIC,)
    if paid_search := _paid_artifact_search_activation_result(ability, text, public_timing=public_timing):
        return paid_search
    if commander_lifelink_activation_matches(ability, text):
        effect, schema = commander_lifelink_instruction()
        return ("paid-commander-lifelink-v1", (effect,), schema,
                (TEMPORARY_QUOTED_GRANT_MECHANIC, "lifelink", "cr-115-targets", "cr-611-continuous-effects"))
    return None


def _compile_zone_and_counter_activation(ability, text, *, source_name, public_timing):
    from ..rules.chosen_color_draw_price import chosen_color_draw_text, draw_effect
    from .impulse_access_templates import shuffled_top_free_play_activation
    from .opponent_library_exile_templates import draw_then_opponent_top_exile_template

    if shuffled_play := shuffled_top_free_play_activation(ability, text, public_timing=public_timing):
        return shuffled_play

    from ..rules.noted_mana import is_noted_mana_charge_ability, noted_mana_charge_effect

    if is_noted_mana_charge_ability(ability):
        return "noted-mana-charge-v1", (noted_mana_charge_effect(),), None, ("cr-122-counters",)
    if ability.zones == ("battlefield",) and not ability.mana_ability:
        if ordered_exile := draw_then_opponent_top_exile_template(text):
            return ordered_exile
    if linked_entry := _linked_death_exile_entry_result(ability, text, source_name=source_name, public_timing=public_timing):
        return linked_entry
    if chosen_color_draw_text(ability.cost_text, text):
        return "chosen-color-paid-draw-v1", (draw_effect(),), None, ("cr-121-drawing-a-card",)
    if silver_exile := silver_loyalty_activation_result(ability, text, public_timing=public_timing):
        return silver_exile
    if void_play := void_counter_play_activation_result(ability, text, public_timing=public_timing):
        return void_play
    if commander_return := commander_return_activation_result(ability, text, public_timing=public_timing):
        return commander_return
    if distinct_land_entry := _distinct_land_counter_activation(ability, text, public_timing=public_timing):
        return distinct_land_entry
    if ordered_owner := ordered_source_owner_hand_entry_activation(ability, text, public_timing=public_timing):
        return ordered_owner
    if source_top := (draw_source_owner_top_activation(ability, text, public_timing=public_timing)
                      or loot_transform_or_graveyard_cast(ability, source_name=source_name, text=text, public_timing=public_timing)):
        return source_top
    from .counter_movement_templates import fixed_counter_movement_activation_result
    from .counter_resolution_effect_templates import chosen_counter_placement_activation_result
    from .controller_library_top_delayed_hand_templates import controller_library_top_delayed_hand_activation
    from .delayed_object_templates import (
        paid_sacrifice_return_template, paid_source_owner_hand_template, target_death_return_activation_template,
    )

    if delayed := paid_sacrifice_return_template(ability, text, public_timing=public_timing):
        return delayed

    if source_return := paid_source_owner_hand_template(ability, text, source_name=source_name, public_timing=public_timing):
        return source_return
    from .discover_templates import distinct_land_prefix_activation
    from .opponent_top_exile_templates import opponent_top_exile_activation_result

    if prefix := distinct_land_prefix_activation(ability, text, public_timing=public_timing):
        return prefix

    if death_return := target_death_return_activation_template(ability, text):
        return death_return
    if placement := chosen_counter_placement_activation_result(ability, text):
        return placement

    if opponent_top := opponent_top_exile_activation_result(ability, text):
        return opponent_top
    if artifact_return := artifact_sacrifice_return_activation(ability, text):
        return artifact_return
    if top_exile := controller_top_exile_activation(ability, text, source_name=source_name, public_timing=public_timing):
        return top_exile
    if private_top := controller_library_top_delayed_hand_activation(ability, text, public_timing=public_timing):
        return private_top
    if movement := fixed_counter_movement_activation_result(ability, text, source_name=source_name):
        return movement
    return None


def compile_activation_result(ability, *, source_name, text, compile_fixed, public_timing=None):
    """Choose an owned activation quantity before the ordinary fixed result."""
    from ..rules.graveyard_counter_batch import compile_activation_result as graveyard_counter_batch

    if (public_timing is None and not ability.mana_ability and not ability.sorcery_speed
            and ability.zones == ("battlefield",) and ability.cost_text == "{3}{R}"
            and text.casefold() == "destroy target artifact. this creature gets +x/+0 until end of turn, where x is that artifact's mana value."):
        move = compile_fixed("Destroy target artifact.")
        pump = compile_fixed("This creature gets +1/+0 until end of turn.")
        if move[0] and pump[0] and len(pump[1]) == 1 and pump[1][0].get("op") == "apply_source_characteristics_until_end_of_turn":
            amount = ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET, characteristic="mana_value")
            return ("destroy-target-source-power-v1", (*move[1], {**pump[1][0], "power": amount.to_dict()}),
                    move[2], tuple(dict.fromkeys((*move[3], *pump[3], SCALAR_AMOUNT_MECHANIC))))
    from .monarch_templates import activated_sacrifice_return_monarch
    if result := activated_sacrifice_return_monarch(ability, text, public_timing=public_timing):
        return result
    if graveyard_result := graveyard_counter_batch(ability, text, public_timing):
        return graveyard_result
    if early := _early_activation_result(ability, text, source_name=source_name, public_timing=public_timing):
        return early
    if ability.loyalty_delta is not None and ability.loyalty_delta < 0 and ability.zones == ("battlefield",):
        from ..rules.repeated_apnap_payment import is_plain_loyalty_removal
        from .affected_player_sacrifice_templates import keep_by_type_template

        if is_plain_loyalty_removal(activated_ability_cost(ability, public_timing=public_timing)):
            if keep_types := keep_by_type_template(text, opponent_loyalty=True):
                return keep_types
    if repeated := fixed_loyalty_discard_round_result(ability, text, public_timing=public_timing):
        return repeated
    if attachment := _controlled_attachment_activation_result(ability, text, public_timing=public_timing):
        return attachment
    from .controlled_creature_main_combat import controlled_untap_combat_activation
    from .meld_pair_templates import meld_pair_activation_template
    from .die_roll_library_depth import die_library_depth_activation
    from ..rules.chosen_attack_turn import INSTRUCTION, TARGET, chosen_attack_turn_activation_matches
    from ..chosen_attack_turn_model import MECHANIC as CHOSEN_ATTACK_MECHANIC
    from ..replacement.immutable import thaw_value

    if (public_timing is None and " ".join(text.casefold().replace("’", "'").split()) ==
            "target opponent chooses any number of creatures they control. during that player's next turn, "
            "the chosen creatures attack if able, and other creatures can't attack. at the beginning of "
            "that turn's end step, destroy each of the chosen creatures that didn't attack this turn."
            and chosen_attack_turn_activation_matches(ability)):
        return ("chosen-creatures-next-attack-turn-v1", (thaw_value(INSTRUCTION),), thaw_value(TARGET),
                (CHOSEN_ATTACK_MECHANIC, "cr-115-targets"))
    from .source_mutation_damage import source_mutation_damage_activation

    if die_depth := die_library_depth_activation(ability, text, public_timing=public_timing):
        return die_depth
    if special := (selected_untap_win_template(ability, text, public_timing=public_timing)
                   or source_mutation_damage_activation(ability, text, public_timing=public_timing)
                   or controlled_untap_combat_activation(ability, text, public_timing=public_timing)
                   or meld_pair_activation_template(ability, text, source_name=source_name, public_timing=public_timing)):
        return special

    if loyalty_or_commander := _compile_loyalty_and_commander_activation(
        ability, text, source_name=source_name, public_timing=public_timing,
    ):
        return loyalty_or_commander
    if zone_or_counter := _compile_zone_and_counter_activation(
        ability, text, source_name=source_name, public_timing=public_timing,
    ):
        return zone_or_counter
    from .proliferate_templates import controlled_arrival_proliferate_activation_result
    return _compile_monstrosity_and_upkeep_activations(ability, compile_fixed, controlled_arrival_proliferate_activation_result, public_timing, source_name, text)


def _compile_monstrosity_and_upkeep_activations(ability, compile_fixed, controlled_arrival_proliferate_activation_result, public_timing, source_name, text):
    if text.casefold().startswith("monstrosity x,"):
        from .self_counter_keyword_actions import controlled_counter_monstrosity_activation

        if monstrosity := controlled_counter_monstrosity_activation(ability, text, public_timing=public_timing):
            return monstrosity
    if proliferate := controlled_arrival_proliferate_activation_result(ability, text, public_timing=public_timing):
        return proliferate
    if (public_timing is PublicActivationTiming.ANY_UPKEEP
            and text.casefold().endswith(" counter from this artifact.")):
        from .counter_removal_templates import fixed_source_counter_removal_effect_template
        result = fixed_source_counter_removal_effect_template(text, card_name=source_name)
        if result is not None:
            return result
    from ..rules.fate_sweep import TEXT, effects
    if (text == TEXT and ability.zones == ("battlefield",) and not ability.mana_ability
            and not ability.sorcery_speed and not ability.activation_conditions):
        return ("destroy-unmarked-nonlands-cleanup-v1", effects(), None,
                ("destroy", "destroy-fixed-set", "cr-122-counters"))
    from .mana_value_destruction import combat_damaged_controller_destruction_template

    if combat_destruction := combat_damaged_controller_destruction_template(ability, text, public_timing=public_timing):
        return combat_destruction
    random_target = random_target_activation_result(ability, source_name=source_name, text=text, public_timing=public_timing)
    if random_target is not None:
        return random_target
    return _compile_fixed_or_announced_activation(ability, source_name, text, compile_fixed, public_timing)


def _compile_fixed_or_announced_activation(ability, source_name, text, compile_fixed, public_timing):
    """Compose the remaining fixed, paid, and announced-value activation results."""
    from ..rules.linked_vehicle_token import (
        MECHANIC as VEHICLE_TOKEN_MECHANIC, TEMPLATE as VEHICLE_TOKEN_TEMPLATE,
        has_vehicle_component_cost, token_effect, validate_closed_ability,
    )

    from .target_player_sequences import compared_opponent_activation

    if compared := compared_opponent_activation(ability, text, public_timing=public_timing):
        return compared
    if has_vehicle_component_cost(ability):
        validate_closed_ability(ability)
        return VEHICLE_TOKEN_TEMPLATE, (token_effect(),), None, (VEHICLE_TOKEN_MECHANIC,)
    from .activation_x_costs import announced_x_activation_effect
    from .temporary_keyword_removal_templates import chosen_temporary_keyword_removal_template
    if ("third time this ability has resolved this turn" in text.casefold()
            and not ability.mana_ability and ability.zones == ("battlefield",)
            and not ability.sorcery_speed and not ability.activation_conditions):
        from .resolution_condition_templates import third_ability_result_template
        if ordinal := third_ability_result_template(
            text, compile_component=compile_fixed,
            cost_schema=activated_ability_cost(ability, public_timing=public_timing),
        ):
            return ordinal
    from ..rules.linked_death_cast import compile_activation as compile_linked_death_cast

    if linked_cast := compile_linked_death_cast(ability, text, public_timing):
        return linked_cast
    from .graveyard_creature_permission_nodes import once_discard_graveyard_creature_template
    from .target_artifact_animation import reviewed_target_artifact_animation
    from .bounded_hand_cast_templates import counter_artifact_hand_cast_template
    from .depleted_pilot_tokens import depleted_pilot_token_result
    from ..rules.landmark_counter_transform import compile_result as landmark_counter_transform_result
    from ..rules.linked_entry_vehicle_copy import compile_result as compile_linked_entry_vehicle_copy
    from ..rules.sacrificed_source_inheritance import template as sacrificed_source_inheritance_template
    from .verse_counter_upkeep_enchantment_templates import verse_counter_sacrifice_activated_template

    from .source_power_legendary_search import source_power_legendary_search
    from .subtype_graveyard_play import subtype_graveyard_play

    scoped_search = source_power_legendary_search(ability, text, source_name=source_name)
    if scoped_search is not None:
        return scoped_search
    if graveyard_play := subtype_graveyard_play(ability, text):
        return graveyard_play

    return (reviewed_target_artifact_animation(text) or depleted_pilot_token_result(text)
        or landmark_counter_transform_result(text)
        or compile_linked_entry_vehicle_copy(ability, text, public_timing=public_timing)
        or counter_artifact_hand_cast_template(text, source_name=source_name)
        or once_discard_graveyard_creature_template(ability, text)
        or _copy_activation_result(ability, source_name=source_name, text=text, public_timing=public_timing)
        or chosen_temporary_keyword_removal_template(ability, text=text, source_name=source_name)
        or source_sacrifice_power_life_result(ability, text, public_timing=public_timing)
        or sacrificed_source_inheritance_template(ability, text, source_name=source_name, public_timing=public_timing)
        or (
            verse_counter_sacrifice_activated_template(text, source_is_enchantment=True)
            if ability.sacrifice_source and "this enchantment" in text.casefold()
            else None
        )
        or sacrificed_source_counter_token_result(ability, text, source_name=source_name, public_timing=public_timing)
        or activation_paid_sacrifice_result(ability, source_name=source_name,
                text=text, compile_fixed=compile_fixed)
        or announced_x_activation_effect(ability, source_name=source_name,
                text=text, compile_fixed=compile_fixed)
        or compile_fixed(text))


def commander_return_activation_result(ability, text, *, public_timing):
    from ..rules.owned_commander_battlefield_return import own_commander_return_activation_result

    if result := own_commander_return_activation_result(ability, text, public_timing=public_timing):
        return result
    if (text.strip().casefold() != "put your commander into your hand from the command zone."
            or ability.zones != ("battlefield",) or ability.mana_ability
            or not commander_return_price_is_closed(activated_ability_cost(ability, public_timing=public_timing))):
        return None
    return ("own-commander-command-return-v1", (commander_return_effect(),), None, (COMMANDER_RETURN_MECHANIC,))


def _additional_loyalty_use_gate(**scope):
    """Resolve explicit activation result gates that inspect the original price."""
    from ..rules.targeted_search_round import (
        TARGET_PLAYER_CAPABILITY, TARGET_PLAYER_MECHANIC, target_player_search_activation_capabilities,
    )

    if TARGET_PLAYER_MECHANIC in scope["mechanics"]:
        required = target_player_search_activation_capabilities(**{
            key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
        })
        if not required:
            return DependencyGate(blockers=(f"capability:{TARGET_PLAYER_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )

    from ..rules.loyalty_permission_programs import (
        ADDITIONAL_USE_CAPABILITY, ADDITIONAL_USE_MECHANIC, additional_loyalty_node_capabilities,
    )

    if ADDITIONAL_USE_MECHANIC in scope["mechanics"]:
        required = additional_loyalty_node_capabilities(**{
            key: scope[key] for key in ("effects", "target_schema", "active_zone", "cost_schema", "mechanics")
        })
        if not required:
            return DependencyGate(blockers=(f"capability:{ADDITIONAL_USE_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return None


def _equipment_unattach_protection_gate(**scope):
    from ..rules.equipment_unattach_protection import (
        CAPABILITY as UNATTACH_PROTECTION_CAPABILITY, MECHANIC as UNATTACH_PROTECTION_MECHANIC,
        equipment_unattach_protection_node_capabilities,
    )
    if UNATTACH_PROTECTION_MECHANIC in scope["mechanics"]:
        required = equipment_unattach_protection_node_capabilities(
            scope["effects"], scope["target_schema"], scope["mechanics"],
        )
        if not required or scope["active_zone"] != "battlefield":
            return DependencyGate(blockers=(f"capability:{UNATTACH_PROTECTION_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return None


def _combat_damaged_controller_destruction_gate(**scope):
    from ..rules.qualified_destruction import (
        COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY, combat_damaged_controller_destruction_node_capabilities,
        combat_damaged_controller_destruction_price, is_combat_damaged_controller_destruction_set,
    )

    if any(is_combat_damaged_controller_destruction_set(effect.get("set")) for effect in scope["effects"]):
        required = combat_damaged_controller_destruction_node_capabilities(scope["effects"], scope["target_schema"])
        if (not required or scope["active_zone"] != "battlefield"
                or not combat_damaged_controller_destruction_price(scope["cost_schema"])):
            return DependencyGate(blockers=(f"capability:{COMBAT_DAMAGED_CONTROLLER_DESTRUCTION_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return None


def _linked_and_vehicle_activation_gate(scope):
    from ..rules.linked_entry_vehicle_copy import CAPABILITY as LINKED_VEHICLE_COPY, node_capabilities as vehicle_copy_capabilities, uses_instruction
    from ..rules.landmark_counter_transform import node_dependencies as landmark_counter_dependencies

    landmark = landmark_counter_dependencies(scope["effects"], scope["target_schema"], scope["cost_schema"])
    if landmark is not None:
        if not landmark or scope["active_zone"] != "battlefield":
            return DependencyGate(blockers=("capability:resolution.effect.public_condition",))
        return explicit_capabilities_gate(
            landmark, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )

    if any(uses_instruction(effect) for effect in scope["effects"]):
        required = vehicle_copy_capabilities(effects=scope["effects"], target_schema=scope["target_schema"],
                                            mechanic_ids=scope["mechanics"], cost_schema=scope["cost_schema"],
                                            active_zone=scope["active_zone"])
        if not required:
            return DependencyGate(blockers=(f"capability:{LINKED_VEHICLE_COPY}",))
        return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])
    from ..rules.linked_exile_copy import (
        LINKED_EXILE_COPY_CAPABILITY, is_announced_linked_copy_price, linked_exile_copy_node_capabilities,
        uses_announced_linked_exile_copy,
    )

    if any(uses_announced_linked_exile_copy(effect) for effect in scope["effects"]):
        required = linked_exile_copy_node_capabilities(effects=scope["effects"], target_schema=scope["target_schema"],
                                                      mechanic_ids=scope["mechanics"])
        if not required or scope["active_zone"] != "battlefield" or not is_announced_linked_copy_price(scope["cost_schema"]):
            return DependencyGate(blockers=(f"capability:{LINKED_EXILE_COPY_CAPABILITY}",))
        return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])
    from ..rules.linked_vehicle_token import CAPABILITY, MECHANIC, node_capabilities

    if MECHANIC in scope["mechanics"]:
        required = node_capabilities(**{
            key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
        })
        if not required:
            return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return None


def _late_mechanic_activation_gate(scope):
    from ..rules import linked_death_cast as linked_cast
    from ..hand_entry_queries import DISTINCT_LAND_ENTRY_CAPABILITY, uses_distinct_land_entry

    if any(uses_distinct_land_entry(effect.get("query")) for effect in scope["effects"]):
        from ..rules.hand_entry_followup import distinct_land_entry_capabilities

        required = distinct_land_entry_capabilities(
            scope["effects"], scope["target_schema"], scope["active_zone"], scope["cost_schema"], scope["mechanics"],
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{DISTINCT_LAND_ENTRY_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )

    if linked_cast.MECHANIC in scope["mechanics"]:
        if (scope["active_zone"] != "battlefield" or scope["target_schema"] is not None
                or not linked_cast.exact_price(scope["cost_schema"])
                or tuple(scope["effects"]) != (linked_cast.instruction("grant"),)):
            return DependencyGate(blockers=(f"capability:{linked_cast.CAPABILITY}",))
        return explicit_capabilities_gate(linked_cast.DEPS, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])

    from ..rules.resolved_graveyard_creature_cast import (
        CAPABILITY as GRAVEYARD_CREATURE_CAPABILITY, DEPENDENCIES as GRAVEYARD_CREATURE_DEPS,
        MECHANIC as GRAVEYARD_CREATURE_MECHANIC, exact_cast_grant_cost, validate_cast_grant_effect,
    )

    if GRAVEYARD_CREATURE_MECHANIC in scope["mechanics"]:
        if (scope["active_zone"] != "battlefield" or scope["target_schema"] is not None
                or len(scope["effects"]) != 1 or not exact_cast_grant_cost(scope["cost_schema"])):
            return DependencyGate(blockers=(f"capability:{GRAVEYARD_CREATURE_CAPABILITY}",))
        try:
            validate_cast_grant_effect(scope["effects"][0])
        except ValueError:
            return DependencyGate(blockers=(f"capability:{GRAVEYARD_CREATURE_CAPABILITY}",))
        return explicit_capabilities_gate(GRAVEYARD_CREATURE_DEPS, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])
    from ..rules.repeated_apnap_payment import (
        FIXED_DISCARD_CAPABILITY, FIXED_DISCARD_MECHANIC, payment_round_node_capabilities,
    )

    if FIXED_DISCARD_MECHANIC in scope["mechanics"]:
        required = payment_round_node_capabilities(
            scope["effects"], scope["target_schema"], scope["cost_schema"], scope["mechanics"],
        )
        if not required or scope["active_zone"] != "battlefield":
            return DependencyGate(blockers=(f"capability:{FIXED_DISCARD_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    from ..rules.ordered_source_owner_hand_entry import (
        CAPABILITY as OWNER_DRAW_LAND_CAPABILITY, MECHANIC as OWNER_DRAW_LAND_MECHANIC,
        ordered_source_owner_hand_entry_capabilities,
    )

    if OWNER_DRAW_LAND_MECHANIC in scope["mechanics"]:
        required = ordered_source_owner_hand_entry_capabilities(
            scope["effects"], scope["target_schema"], scope["active_zone"], scope["cost_schema"], scope["mechanics"],
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{OWNER_DRAW_LAND_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    from ..rules.chosen_attack_turn import chosen_attack_turn_node_capabilities
    from ..chosen_attack_turn_model import MECHANIC as CHOSEN_ATTACK_MECHANIC

    if CHOSEN_ATTACK_MECHANIC in scope["mechanics"]:
        required = chosen_attack_turn_node_capabilities(**{
            key: scope[key] for key in ("effects", "target_schema", "mechanics", "cost_schema")
        })
        if not required or scope["active_zone"] != "battlefield":
            return DependencyGate(blockers=(f"mechanic:{CHOSEN_ATTACK_MECHANIC}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return None


def activation_result_dependency_gate(**scope):
    """Resolve explicit activation result gates that inspect the original price."""
    from .target_player_sequences import compared_opponent_gate

    from ..rules.sacrifice_return_monarch import CAPABILITY, MECHANIC, OP, node_capabilities
    if MECHANIC in scope["mechanics"] or any(row.get("op") == OP for row in scope["effects"]):
        required = node_capabilities(**{k: scope[k] for k in (
            "effects", "target_schema", "mechanics", "active_zone", "cost_schema")})
        if not required:
            return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
        return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])
    if compared := compared_opponent_gate(**scope):
        return compared
    from ..rules.fate_sweep import FIELD, DEPENDENCIES, validate_pair, price_matches
    if any(FIELD in row for row in scope["effects"]):
        try:
            required = validate_pair(scope["effects"], scope["target_schema"])
            if scope["active_zone"] != "battlefield" or not price_matches(scope["cost_schema"]):
                raise ValueError("Incorrect activation price")
        except ValueError:
            return DependencyGate(blockers=(f"capability:{DEPENDENCIES[-1]}",))
        return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])

    from .source_blocked_combat import must_block_source_activation_gate

    if SCALAR_AMOUNT_MECHANIC in scope["mechanics"] and len(scope["effects"]) == 2:
        from ..rules.removal_power import removal_power_dependencies
        deps = removal_power_dependencies(scope["effects"], scope["target_schema"], scope["cost_schema"])
        if deps and scope["active_zone"] == "battlefield":
            return explicit_capabilities_gate(deps, capability_registry=scope["capability_registry"],
                                              capability_profile=scope["capability_profile"])
    if must_block := must_block_source_activation_gate(**scope):
        return must_block
    from ..rules.public_zone_move_capability_shapes import SELECTED_GRAVEYARDS_DRAW_MECHANIC, selected_graveyards_draw_capabilities

    if SELECTED_GRAVEYARDS_DRAW_MECHANIC in scope["mechanics"]:
        required = selected_graveyards_draw_capabilities(**{
            key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
        })
        if not required:
            return DependencyGate(blockers=(f"mechanic:{SELECTED_GRAVEYARDS_DRAW_MECHANIC}",))
        return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])
    from .owned_graveyard_turn_play import activated_owned_graveyard_turn_play_gate
    from .tap_mill_turn_play import tap_mill_play_activation_gate

    if tap_mill := tap_mill_play_activation_gate(**scope):
        return tap_mill
    if graveyard := activated_owned_graveyard_turn_play_gate(**scope):
        return graveyard
    from .source_power_legendary_search import source_power_legendary_search_gate
    from .subtype_graveyard_play import subtype_graveyard_play_gate

    if scoped := source_power_legendary_search_gate(**scope) or subtype_graveyard_play_gate(**scope):
        return scoped
    if linked := _linked_and_vehicle_activation_gate(scope):
        return linked
    from .selected_untap_gate import selected_untap_win_gate
    from .target_artifact_animation import target_artifact_animation_gate
    from .bounded_hand_cast_templates import counter_artifact_hand_cast_activation_gate
    from .depleted_pilot_tokens import depleted_pilot_token_gate
    from .commander_entry_counter_riders import commander_entry_counter_activation_gate
    from .experience_results import experience_watched_death_gate
    for gate in (commander_entry_counter_activation_gate, experience_watched_death_gate,
                 _additional_loyalty_use_gate, _equipment_unattach_protection_gate,
                 selected_untap_win_gate, target_artifact_animation_gate,
                 counter_artifact_hand_cast_activation_gate, depleted_pilot_token_gate,
                 _combat_damaged_controller_destruction_gate):
        if result := gate(**scope):
            return result
    if late := _late_mechanic_activation_gate(scope):
        return late
    return _remaining_paid_activation_dependency_gate(scope)


def _remaining_paid_activation_dependency_gate(scope):
    from .die_roll_library_depth import die_library_depth_activation_gate
    from ..rules.chosen_damage_redirection import (
        CAPABILITY as CHOSEN_REDIRECTION_CAPABILITY, MECHANIC as CHOSEN_REDIRECTION_MECHANIC,
        chosen_damage_redirection_capabilities, uses_chosen_damage_redirection,
    )

    from ..fixed_counter_movement_model import (
        FIXED_COUNTER_MOVEMENT_OPERATION, SOURCE_BOUND_COUNTER_MOVEMENT_VERSION,
        SOURCE_GIVES_COUNTERS_THEN_DRAW, SOURCE_RECEIVES_MISSING_KINDS,
        SOURCE_ONE_TO_CREATURE, SOURCE_ONE_TO_CREATURE_VERSION,
    )

    effects = scope["effects"]
    if (scope["active_zone"] == "battlefield" and len(effects) == 1
            and effects[0].get("op") == FIXED_COUNTER_MOVEMENT_OPERATION
            and (effects[0].get("schema_version"), effects[0].get("form")) in (
                (SOURCE_BOUND_COUNTER_MOVEMENT_VERSION, SOURCE_RECEIVES_MISSING_KINDS),
                (SOURCE_BOUND_COUNTER_MOVEMENT_VERSION, SOURCE_GIVES_COUNTERS_THEN_DRAW),
                (SOURCE_ONE_TO_CREATURE_VERSION, SOURCE_ONE_TO_CREATURE),
            )):
        from ..rules.fixed_counter_movement import fixed_counter_movement_node_capabilities

        required = fixed_counter_movement_node_capabilities(
            effects=effects, target_schema=scope["target_schema"],
            mechanic_ids=scope["mechanics"], cost_schema=scope["cost_schema"],
        )
        if required:
            return explicit_capabilities_gate(
                required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
            )

    if keep_types := opponent_keep_types_activation_gate(**scope):
        return keep_types
    if die_depth := die_library_depth_activation_gate(**scope):
        return die_depth
    if CHOSEN_REDIRECTION_MECHANIC in scope["mechanics"] or uses_chosen_damage_redirection(scope["effects"]):
        required = chosen_damage_redirection_capabilities(**{
            key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
        })
        if not required:
            return DependencyGate(blockers=(f"capability:{CHOSEN_REDIRECTION_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    from ..semantic_runtime.random_hand_look import (
        LOOK_RANDOM_HAND_CARD_CAPABILITY, LOOK_RANDOM_HAND_CARD_MECHANIC, random_hand_look_node_capabilities,
    )
    if LOOK_RANDOM_HAND_CARD_MECHANIC in scope["mechanics"]:
        required = random_hand_look_node_capabilities(
            effects=scope["effects"], target_schema=scope["target_schema"], mechanic_ids=scope["mechanics"],
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{LOOK_RANDOM_HAND_CARD_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    from ..semantic_runtime.announced_unblockable_power import (
        ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY, ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC,
        announced_unblockable_power2_node_capabilities,
    )
    from ..semantic_runtime.damage_and_controller_draw_x import (
        DAMAGE_AND_DRAW_X_CAPABILITY, DAMAGE_AND_DRAW_X_MECHANIC, damage_and_draw_x_node_capabilities,
    )
    from ..semantic_runtime.turn_graveyard_loss import (
        TURN_GRAVEYARD_LOSS_CAPABILITY, TURN_GRAVEYARD_LOSS_MECHANIC, turn_graveyard_loss_node_capabilities,
    )
    from ..semantic_runtime.goad_draw_mana import (
        GOAD_DRAW_ADD_RED_CAPABILITY, GOAD_DRAW_ADD_RED_MECHANIC, goad_draw_add_red_node_capabilities,
    )
    from ..semantic_runtime.roll_d4_treasure_pass_right import (
        ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY, ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC,
        roll_d4_treasures_pass_right_node_capabilities,
    )
    from ..semantic_runtime.target_become_prepared import (
        TARGET_BECOME_PREPARED_CAPABILITY, TARGET_BECOME_PREPARED_MECHANIC,
        target_become_prepared_node_capabilities,
    )
    from ..semantic_runtime.multi_zone_artifact_copy import (
        MULTI_ZONE_ARTIFACT_COPY_CAPABILITY, MULTI_ZONE_ARTIFACT_COPY_MECHANIC,
        multi_zone_artifact_copy_node_capabilities,
    )
    from ..semantic_runtime.ghost_vacuum import (
        GHOST_VACUUM_CAPABILITY, GHOST_VACUUM_EXILE_MECHANIC, GHOST_VACUUM_RETURN_MECHANIC,
        ghost_vacuum_node_capabilities,
    )
    for mechanic, cap, resolver in (
        (ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC, ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY, announced_unblockable_power2_node_capabilities),
        (DAMAGE_AND_DRAW_X_MECHANIC, DAMAGE_AND_DRAW_X_CAPABILITY, damage_and_draw_x_node_capabilities),
        (TURN_GRAVEYARD_LOSS_MECHANIC, TURN_GRAVEYARD_LOSS_CAPABILITY, turn_graveyard_loss_node_capabilities),
        (GOAD_DRAW_ADD_RED_MECHANIC, GOAD_DRAW_ADD_RED_CAPABILITY, goad_draw_add_red_node_capabilities),
        (ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC, ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY, roll_d4_treasures_pass_right_node_capabilities),
        (TARGET_BECOME_PREPARED_MECHANIC, TARGET_BECOME_PREPARED_CAPABILITY, target_become_prepared_node_capabilities),
        (MULTI_ZONE_ARTIFACT_COPY_MECHANIC, MULTI_ZONE_ARTIFACT_COPY_CAPABILITY, multi_zone_artifact_copy_node_capabilities),
        (GHOST_VACUUM_EXILE_MECHANIC, GHOST_VACUUM_CAPABILITY, ghost_vacuum_node_capabilities),
        (GHOST_VACUUM_RETURN_MECHANIC, GHOST_VACUUM_CAPABILITY, ghost_vacuum_node_capabilities),
    ):
        if mechanic in scope["mechanics"]:
            required = resolver(
                effects=scope["effects"], target_schema=scope["target_schema"], mechanic_ids=scope["mechanics"],
            )
            if not required:
                return DependencyGate(blockers=(f"capability:{cap}",))
            return explicit_capabilities_gate(
                required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
            )

    return _remaining_activation_dependency_gate(scope, explicit_capabilities_gate)


def _remaining_activation_dependency_gate(scope, explicit_capabilities_gate):
    from ..rules.activation.paid_characteristic_results import PAID_TOUGHNESS_FOOD_MECHANIC, paid_toughness_food_node_capabilities

    if PAID_TOUGHNESS_FOOD_MECHANIC in scope["mechanics"]:
        required = paid_toughness_food_node_capabilities(**{
            key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
        })
        if not required:
            return DependencyGate(blockers=(f"mechanic:{PAID_TOUGHNESS_FOOD_MECHANIC}",))
        return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                          capability_profile=scope["capability_profile"])
    from .delayed_object_templates import paid_sacrifice_return_gate, target_death_return_activation_gate
    from .impulse_access_templates import shuffled_top_free_play_activation_gate
    from .meld_pair_templates import meld_pair_activation_gate
    from .finite_damage_redirection_nodes import finite_damage_redirection_gate
    from .opponent_library_exile_templates import draw_then_opponent_exile_activation_gate
    from .controlled_creature_main_combat import controlled_untap_combat_activation_gate
    from .proliferate_templates import controlled_arrival_proliferate_activation_gate
    from ..rules.next_personal_turn_protection import activated_protection_node_capabilities
    from ..rules.loyalty_damage import loyalty_damage_capabilities
    from ..rules.loyalty_stun import announced_stun_activation_capabilities
    from ..rules.surveil_nonland_return import recovery_surveil_activation_capabilities
    from ..rules.grouped_controller_tap_state import grouped_loyalty_activation_dependencies
    from ..rules.sacrificed_source_inheritance import node_capabilities as inheritance_capabilities
    from ..rules.verse_counter_upkeep_enchantment import verse_counter_sacrifice_node_capabilities

    result_scope = {key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")}
    if scoped_result := (announced_stun_activation_capabilities(**result_scope)
                         or recovery_surveil_activation_capabilities(**result_scope)
                         or grouped_loyalty_activation_dependencies(**result_scope)
                         or inheritance_capabilities(**result_scope)
                         or verse_counter_sacrifice_node_capabilities(scope["effects"])):
        return explicit_capabilities_gate(
            scoped_result, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    if loyalty_damage := loyalty_damage_capabilities(**result_scope):
        return explicit_capabilities_gate(
            loyalty_damage, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )

    required = activated_protection_node_capabilities(
        effects=scope["effects"], target_schema=scope["target_schema"], mechanics=scope["mechanics"],
        active_zone=scope["active_zone"], cost_schema=scope["cost_schema"],
    )
    if required:
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    from ..rules.paid_artifact_library_search import paid_artifact_search_node_capabilities

    required = paid_artifact_search_node_capabilities(
        effects=scope["effects"], target_schema=scope["target_schema"], mechanics=scope["mechanics"],
        active_zone=scope["active_zone"], cost_schema=scope["cost_schema"],
    )
    if required:
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return (controlled_untap_combat_activation_gate(**scope) or meld_pair_activation_gate(**scope) or fixed_loyalty_spell_result_gate(**scope) or paid_type_activation_gate(**scope) or enchantment_loyalty_activation_gate(**scope) or commander_lifelink_gate(**scope) or noted_mana_charge_gate(**scope)
            or loot_transform_and_graveyard_cast_gate(**scope)
            or controller_top_exile_activation_gate(**scope)
            or draw_then_opponent_exile_activation_gate(**scope)
            or shuffled_top_free_play_activation_gate(**scope)
            or draw_source_owner_top_activation_gate(**scope) or linked_loyalty_activation_gate(**scope)
            or finite_damage_redirection_gate(**scope) or either_commander_return_gate(**scope)
            or source_sacrifice_power_life_gate(**scope)
            or sacrificed_source_counter_token_gate(**scope)
            or paid_damage_mana_value_gate(**scope)
            or paid_sacrifice_return_gate(**scope)
            or target_death_return_activation_gate(**scope) or controlled_arrival_proliferate_activation_gate(**scope)
            or silver_loyalty_activation_gate(**scope) or void_counter_play_activation_gate(**scope)
            or next_turn_artifact_animation_gate(**scope)
            or artifact_sacrifice_return_activation_gate(**scope))


def opponent_keep_types_activation_gate(*, effects, target_schema, mechanics, active_zone, cost_schema,
                                        capability_registry, capability_profile):
    from ..rules.keep_permanents_by_type import (
        CONTROLLER_CREATURE_KEEP_CAPABILITY, CONTROLLER_CREATURE_KEEP_MODE,
        KEEP_PERMANENTS_BY_TYPE_OPERATION, OPPONENT_KEEP_TYPES_CAPABILITY, OPPONENT_KEEP_TYPES_MODE,
        OPPONENT_NONLAND_KEEP_MODE,
        keep_by_type_capabilities,
    )
    from ..rules.repeated_apnap_payment import is_plain_loyalty_removal

    if len(effects) != 1 or effects[0].get("op") != KEEP_PERMANENTS_BY_TYPE_OPERATION:
        return None
    capability = {OPPONENT_KEEP_TYPES_MODE: OPPONENT_KEEP_TYPES_CAPABILITY,
                  OPPONENT_NONLAND_KEEP_MODE: OPPONENT_KEEP_TYPES_CAPABILITY,
                  CONTROLLER_CREATURE_KEEP_MODE: CONTROLLER_CREATURE_KEEP_CAPABILITY}.get(effects[0].get("mode"))
    if capability is None:
        return None
    if active_zone != "battlefield" or not is_plain_loyalty_removal(cost_schema):
        return DependencyGate(blockers=(f"capability:{capability}",))
    try:
        required = keep_by_type_capabilities(effects[0], target_schema)
    except (TypeError, ValueError):
        return DependencyGate(blockers=(f"capability:{capability}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def next_turn_artifact_animation_gate(*, effects, target_schema, mechanics, active_zone, cost_schema,
                                     capability_registry, capability_profile, **unused):
    from ..rules.resolution_characteristic_shapes import (
        NEXT_TURN_ARTIFACT_ANIMATION_CAPABILITY, is_next_turn_artifact_animation,
        next_turn_artifact_animation_activation_capabilities,
    )

    if not any(is_next_turn_artifact_animation(effect) for effect in effects):
        return None
    required = next_turn_artifact_animation_activation_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        active_zone=active_zone, cost_schema=cost_schema,
    )
    if not required:
        return DependencyGate(blockers=(f"capability:{NEXT_TURN_ARTIFACT_ANIMATION_CAPABILITY}",))
    return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                      capability_profile=capability_profile)


def paid_type_activation_gate(*, effects, target_schema, mechanics, active_zone, cost_schema,
                              capability_registry, capability_profile):
    from ..paid_activation_card_types import CAPABILITY, MECHANIC, paid_type_capabilities, uses_paid_type_condition

    if MECHANIC not in mechanics and not any(uses_paid_type_condition(effect) for effect in effects):
        return None
    required = paid_type_capabilities(effects=effects, target_schema=target_schema,
                                     mechanic_ids=mechanics, cost_schema=cost_schema)
    if not required or active_zone != "battlefield":
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )



def enchantment_loyalty_activation_gate(**scope):
    from ..rules.enchantment_loyalty_results import enchantment_loyalty_node_capabilities

    required = enchantment_loyalty_node_capabilities(**{
        key: scope[key] for key in ("effects", "target_schema", "mechanics", "active_zone", "cost_schema")
    })
    if required:
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return None


def either_commander_return_gate(**scope):
    from ..rules.owned_commander_battlefield_return import own_commander_return_node_capabilities

    required = own_commander_return_node_capabilities(
        effects=scope["effects"], active_zone=scope["active_zone"], target_schema=scope["target_schema"],
        mechanics=scope["mechanics"], cost_schema=scope["cost_schema"],
    )
    if required:
        return explicit_capabilities_gate(
            required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
        )
    return commander_return_activation_gate(**scope)


def commander_lifelink_gate(**scope):
    from ..rules.commander_lifelink import commander_lifelink_node_capabilities

    effects = scope["effects"]
    if len(effects) != 1 or scope["active_zone"] != "battlefield":
        return None
    required = commander_lifelink_node_capabilities(
        effects[0], scope["target_schema"], scope["mechanics"], scope["cost_schema"],
    )
    if not required:
        return None
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )


def noted_mana_charge_gate(**scope):
    from ..rules.noted_mana import NOTED_MANA_CAPABILITY, noted_mana_charge_effect, noted_mana_cost_is_closed

    if (tuple(scope["effects"]) != (noted_mana_charge_effect(),)
            or scope["active_zone"] != "battlefield" or scope["target_schema"] is not None
            or not noted_mana_cost_is_closed(scope["cost_schema"], charge=True)):
        return None
    return explicit_capabilities_gate(
        (NOTED_MANA_CAPABILITY, "counter.producer.fixed_effect"),
        capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )


def artifact_sacrifice_return_activation(ability, text):
    from ..rules.artifact_sacrifice_return import (
        ARTIFACT_SACRIFICE_RETURN_MECHANIC, artifact_sacrifice_return_payload, artifact_sacrifice_return_targets,
    )

    printed = " ".join(text.split()).casefold().replace("’", "'")
    expected = ("choose target artifact a player controls and target artifact card in that player's graveyard. "
                "if both targets are still legal as this ability resolves, that player simultaneously sacrifices "
                "the artifact and returns the artifact card to the battlefield.")
    if printed != expected or ability.zones != ("battlefield",) or ability.mana_ability or not ability.tap_source:
        return None
    return ("simultaneous-artifact-sacrifice-return-v1", (artifact_sacrifice_return_payload(),),
            artifact_sacrifice_return_targets(), (ARTIFACT_SACRIFICE_RETURN_MECHANIC, "cr-115-targets"))


def artifact_sacrifice_return_activation_gate(**scope):
    from ..rules.artifact_sacrifice_return import (
        ARTIFACT_SACRIFICE_RETURN_CAPABILITY, ARTIFACT_SACRIFICE_RETURN_MECHANIC,
        artifact_sacrifice_return_dependencies,
    )

    if ARTIFACT_SACRIFICE_RETURN_MECHANIC not in scope["mechanics"]:
        return None
    required = artifact_sacrifice_return_dependencies(scope["effects"], scope["target_schema"])
    if not required or scope["active_zone"] != "battlefield" or scope["cost_schema"].get("tap_source") is not True:
        return DependencyGate(blockers=(f"capability:{ARTIFACT_SACRIFICE_RETURN_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )


def _distinct_land_counter_activation(ability, text, *, public_timing):
    if (public_timing is not None or ability.cost_text != "{6}, {T}" or not ability.tap_source
            or ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or " ".join(text.casefold().replace("’", "'").split()) != (
                "you may put a creature or spacecraft card from your hand onto the battlefield. "
                "it enters with x additional +1/+1 counters on it if it's a creature and x additional "
                "charge counters on it if it's a spacecraft, where x is the number of differently named lands you control."
            )):
        return None
    from ..rules.hand_entry_followup import DISTINCT_LAND_ENTRY_TEMPLATE, distinct_land_entry_effect

    return (DISTINCT_LAND_ENTRY_TEMPLATE, (distinct_land_entry_effect(),), None,
            ("fixed-private-hand-entry", "fixed-public-zone-move"))


def ordered_source_owner_hand_entry_activation(ability, text, *, public_timing):
    from ..rules.ordered_source_owner_hand_entry import (
        MECHANIC, TEMPLATE, controller_owner_draw_land_effects, has_pendant_price,
    )
    from .hand_entry_templates import fixed_draw_then_hand_entry_template
    from ..rules.closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_MECHANIC

    normalized = " ".join(text.casefold().replace("’", "'").split())
    first = "draw a card, then you may put a land card from your hand onto the battlefield."
    owner = "this artifact's owner draws a card, then that player may put a land card from their hand onto the battlefield."
    if (normalized != first + " " + owner or ability.zones != ("battlefield",) or ability.mana_ability
            or not has_pendant_price(activated_ability_cost(ability, public_timing=public_timing))):
        return None
    normal = fixed_draw_then_hand_entry_template(first)
    effects = controller_owner_draw_land_effects()
    if normal is None or normal[1] != effects[:2]:
        return None
    ordinary_mechanics = tuple(value for value in normal[3] if value != CLOSED_EFFECT_PROGRAM_MECHANIC)
    return TEMPLATE, effects, None, (MECHANIC, *ordinary_mechanics)


def draw_source_owner_top_activation(ability, text, *, public_timing):
    from ..rules.owner_library_position_shapes import DRAW_SOURCE_OWNER_TOP_MECHANIC, draw_source_owner_top_effects, has_exact_tap_price

    if (ability.mana_ability or ability.zones != ('battlefield',)
            or not has_exact_tap_price(activated_ability_cost(ability, public_timing=public_timing))
            or re.fullmatch(r"Draw a card, then put this artifact on top of its owner['’]s library\.", text, re.I) is None):
        return None
    return 'draw-then-source-owner-top-v1', draw_source_owner_top_effects(), None, (DRAW_SOURCE_OWNER_TOP_MECHANIC,)


def draw_source_owner_top_activation_gate(
    *, effects, target_schema, mechanics, active_zone, cost_schema, capability_registry, capability_profile,
):
    from ..rules.owner_library_position_shapes import (
        DRAW_SOURCE_OWNER_TOP_CAPABILITY, DRAW_SOURCE_OWNER_TOP_FIELD, draw_source_owner_top_capabilities,
    )

    if not any(DRAW_SOURCE_OWNER_TOP_FIELD in effect for effect in effects):
        return None
    required = draw_source_owner_top_capabilities(effects, target_schema, active_zone, cost_schema, mechanics)
    if not required:
        return DependencyGate(blockers=(f'capability:{DRAW_SOURCE_OWNER_TOP_CAPABILITY}',))
    return explicit_capabilities_gate(required, capability_registry=capability_registry, capability_profile=capability_profile)


def linked_loyalty_activation_gate(
    *, effects, target_schema, mechanics, active_zone, cost_schema, capability_registry, capability_profile,
):
    from ..rules.linked_loyalty_exile_model import LOYALTY_X_CAPABILITY
    from ..rules.linked_loyalty_exile_shapes import (
        fixed_announced_loyalty_result_capabilities, linked_loyalty_activation_capabilities,
        loyalty_artifact_search_activation_capabilities, uses_linked_loyalty_activation,
    )

    if not uses_linked_loyalty_activation(effects, cost_schema):
        return None
    scope = {
        "effects": effects, "target_schema": target_schema, "active_zone": active_zone, "cost_schema": cost_schema,
    }
    required = (
        linked_loyalty_activation_capabilities(**scope)
        or loyalty_artifact_search_activation_capabilities(**scope)
        or fixed_announced_loyalty_result_capabilities(**scope, mechanics=mechanics)
    )
    if not required:
        return DependencyGate(blockers=(f"capability:{LOYALTY_X_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def paid_damage_mana_value_gate(*, capability_registry, capability_profile, **scope):
    from ..rules.activation.paid_mana_value_damage import (
        PAID_DAMAGE_MANA_VALUE_MECHANIC, paid_damage_mana_value_node_capabilities,
    )

    if PAID_DAMAGE_MANA_VALUE_MECHANIC not in scope["mechanics"]:
        return None
    required = paid_damage_mana_value_node_capabilities(**scope)
    if not required:
        return DependencyGate(blockers=(f"mechanic:{PAID_DAMAGE_MANA_VALUE_MECHANIC}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def sacrificed_source_counter_token_result(ability, text, *, source_name, public_timing):
    body = re.fullmatch(
        r"Create a 2/2 green Spider creature token with reach for each counter on (?P<source>.+?)[.]",
        text, re.I,
    )
    if body is None or ability.mana_ability or not ability.sorcery_speed or ability.activation_conditions:
        return None
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type

    source = body["source"]
    if (not (source_self_permanent_type(source) or SourceReferenceSpec(source_name).matches(source))
            or ability.zones != ("battlefield",)
            or not source_tap_sacrifice_price_is_closed(
                activated_ability_cost(ability, public_timing=public_timing), with_mana=False,
            )):
        return None
    return (
        "sacrificed-source-counter-total-tokens-v1", (sacrificed_source_counter_token_effect(),), None,
        (SACRIFICED_SOURCE_COUNTER_TOKEN_MECHANIC, SCALAR_AMOUNT_MECHANIC, "cr-111-tokens", "reach"),
    )


def sacrificed_source_counter_token_gate(*, capability_registry, capability_profile, **scope):
    if SACRIFICED_SOURCE_COUNTER_TOKEN_MECHANIC not in scope["mechanics"]:
        return None
    required = sacrificed_source_counter_token_capabilities(**scope)
    if not required:
        return DependencyGate(blockers=(f"mechanic:{SACRIFICED_SOURCE_COUNTER_TOKEN_MECHANIC}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def source_sacrifice_power_life_result(ability, text, *, public_timing):
    if (
        text.casefold() != "you gain life equal to its power."
        or ability.mana_ability or ability.zones != ("battlefield",) or ability.sorcery_speed
        or ability.activation_conditions
        or not source_sacrifice_power_price_is_closed(activated_ability_cost(ability, public_timing=public_timing))
    ):
        return None
    return (
        SOURCE_SACRIFICE_POWER_LIFE_TEMPLATE, (source_sacrifice_power_life_effect(),), None,
        (SOURCE_SACRIFICE_POWER_LIFE_MECHANIC, SCALAR_AMOUNT_MECHANIC, "cr-119-life"),
    )


def source_sacrifice_power_life_gate(*, capability_registry, capability_profile, **scope):
    if SOURCE_SACRIFICE_POWER_LIFE_MECHANIC not in scope["mechanics"]:
        return None
    required = source_sacrifice_power_life_capabilities(**scope)
    if not required:
        return DependencyGate(blockers=(f"mechanic:{SOURCE_SACRIFICE_POWER_LIFE_MECHANIC}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )


def commander_return_activation_gate(
    *, effects, target_schema, mechanics, active_zone, cost_schema, capability_registry, capability_profile,
):
    if not any(COMMANDER_RETURN_FIELD in effect for effect in effects):
        return None
    required = commander_return_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    if not required or active_zone != "battlefield" or not commander_return_price_is_closed(cost_schema):
        return DependencyGate(blockers=(f"capability:{COMMANDER_RETURN_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )


_RANDOM_ACTIVATION_DAMAGE = re.compile(
    r"(?P<ordinary>.+ deals [1-9][0-9]* damage to any target) chosen at random\.?",
    re.IGNORECASE,
)


def random_target_activation_result(ability, *, source_name, text, public_timing):
    match = _RANDOM_ACTIVATION_DAMAGE.fullmatch(text.strip())
    if match is None or ability.mana_ability or ability.zones != ("battlefield",):
        return None
    from ..rules.random_activation_target import RANDOM_ACTIVATION_TARGET_FIELD, random_activation_has_tap_price
    from .damage_templates import fixed_damage_effect_template

    if not random_activation_has_tap_price(activated_ability_cost(ability, public_timing=public_timing)):
        return None
    damage = fixed_damage_effect_template(match["ordinary"] + ".", card_name=source_name)
    if damage is None:
        return None
    _, effects, schema, mechanics = damage.compiled()
    effect, = effects
    return (
        "damage-random-activation-target-v1", ({**effect, RANDOM_ACTIVATION_TARGET_FIELD: 1},), schema, mechanics,
    )


def activation_paid_sacrifice_result(ability, *, source_name, text, compile_fixed):
    cost = activated_ability_cost(ability)
    if text.strip().casefold() == "this creature gets +x/+0 until end of turn, where x is the sacrificed enchantment's mana value.":
        from ..rules.activation.paid_characteristic_price import activation_enchantment_sacrifice_choice, paid_enchantment_pump_effect
        from ..scalar_effect_amount_model import PAID_SACRIFICE_MANA_VALUE_MECHANIC

        if not ability.mana_ability and activation_enchantment_sacrifice_choice(cost) is not None:
            return ("paid-enchantment-source-power-v1", (paid_enchantment_pump_effect(),), None,
                    ("cr-611-continuous-effects", "fixed-source-characteristics-until-end-of-turn",
                     SCALAR_AMOUNT_MECHANIC, PAID_SACRIFICE_MANA_VALUE_MECHANIC))
    from ..rules.activation.paid_mana_value_damage import (
        PAID_DAMAGE_MANA_VALUE_MECHANICS, PAID_DAMAGE_MANA_VALUE_TEMPLATE, PRINTED_PAID_DAMAGE_RESULT,
        paid_damage_mana_value_effect, paid_damage_mana_value_price_is_closed, paid_damage_mana_value_target_schema,
    )

    if (
        not ability.boast and not ability.mana_ability and not ability.sorcery_speed
        and not ability.activation_conditions and ability.zones == ("battlefield",)
        and paid_damage_mana_value_price_is_closed(cost, artifact=True)
        and text.strip().casefold().replace("’", "'") in {
            f"{name.casefold()} deals damage equal to the sacrificed artifact's mana value to any target."
            for name in (source_name, source_name.partition(",")[0], "this creature", "this artifact")
        }
    ):
        return (
            "paid-artifact-mana-value-damage-v1", (paid_damage_mana_value_effect(artifact=True),),
            paid_damage_mana_value_target_schema(), PAID_DAMAGE_MANA_VALUE_MECHANICS,
        )
    if (
        ability.boast and not ability.mana_ability and not ability.sorcery_speed
        and ability.zones == ("battlefield",)
        and text.strip().casefold().replace("’", "'") == PRINTED_PAID_DAMAGE_RESULT.casefold()
        and paid_damage_mana_value_price_is_closed(cost)
    ):
        return (
            PAID_DAMAGE_MANA_VALUE_TEMPLATE, (paid_damage_mana_value_effect(),),
            paid_damage_mana_value_target_schema(), PAID_DAMAGE_MANA_VALUE_MECHANICS,
        )
    if ability.mana_ability or activation_creature_sacrifice_choice(cost, allow_life_payment=True) is None:
        return None
    from .paid_sacrifice_condition_templates import paid_sacrifice_condition_template

    if activation_creature_sacrifice_choice(cost) is not None and (conditioned := paid_sacrifice_condition_template(
        text, cost_schema=cost, compile_fixed=compile_fixed, activation=True, source_name=source_name,
    )):
        return conditioned
    from ..native_rules import native

    if native.PaidSacrificeAmountCompiler.is_activation_power_draw_text(text):
        text = "Draw X cards, where X is the sacrificed creature's power."
    compiled = _paid_sacrifice_stat_template(text, source_name=source_name, compile_fixed=compile_fixed)
    if compiled is None:
        return None
    template, effects, schema, mechanics = compiled
    if not effects or any(effect.get('op') == 'mana' for effect in effects):
        return None
    def convert(value):
        if isinstance(value, Mapping):
            if value.get('kind') == SCALAR_AMOUNT_KIND:
                spec = ScalarEffectAmountSpec.from_dict(value)
                if spec.origin is not ScalarAmountOrigin.PAID_SACRIFICE_CREATURE:
                    raise ValueError('Activation paid result requires its isolated paid creature stat')
                return replace(spec, origin=ScalarAmountOrigin.PAID_ACTIVATION_CREATURE, schema_version=13).to_dict()
            return {k: convert(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(convert(v) for v in value)
        return value
    return ('activation-' + template, tuple(convert(e) for e in effects), schema,
        tuple(m for m in mechanics if m != PAID_SACRIFICE_STAT_MECHANIC) + (ACTIVATION_PAID_STAT_MECHANIC,))
