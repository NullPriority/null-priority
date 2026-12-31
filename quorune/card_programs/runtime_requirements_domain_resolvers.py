"""Domain runtime requirement resolvers for values, declarations, and battlefield rules."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
def collect_characteristic_quantity_requirements(program: Any, values: Any, mods: Mapping[str, Any]):
    required = set(mods["_m2_characteristic_fragments"].characteristic_quantity_capabilities((*values, program.event_condition)))
    blockers = set()
    try:
        mods["_m2_rules_live_modifier_quantities"].validate_chosen_color_definition_program(program, required)
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_color_definition:invalid:{exc}")
    return required, blockers


def collect_fixed_damage_value_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    """Check the runtime owners for fixed and announced damage results."""
    try:
        required.update(mods["_m2_rules_enchantment_loyalty_results"].loyalty_result_runtime_dependencies(program))

        required.update(mods["_m2_rules_announced_three_target_damage"].program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_loyalty_damage:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_fixed_dual_damage"].fixed_dual_damage_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_fixed_target_controller_damage:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_combat_player_creature_damage"].combat_player_creature_damage_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_combat_player_creature_damage:invalid:{exc}")


def collect_turn_damage_value_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    for name, resolve in (
        ("turn_damage_prevention", mods["_m2_rules_damage_capability_shapes"].turn_damage_prevention_runtime_dependencies),
        ("turn_damage_recovery", mods["_m2_rules_damage_capability_shapes"].turn_damage_recovery_runtime_dependencies),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{name}:invalid:{exc}")


def collect_value_requirements(program: Any, mods: Mapping[str, Any]):
    """Infer the existing minima for typed values and their public predicates."""
    values = (program.effects, program.handlers, program.target_schema, program.cost_schema)
    required, blockers = mods["_characteristic_quantity_runtime_requirements"](program, values)
    try:
        required.update(mods["_m2_rules_apnap_counter_attack_truce"].counter_attack_truce_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_apnap_counter_attack_truce:invalid:{exc}")
    try:required.update(mods["_m2_rules_event_optional_draw_shapes"].event_optional_draw_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_event_optional_draw:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_public_life_gain_scopes"].public_life_gain_runtime_dependencies(program))
        required.update(mods["_m2_rules_fixed_controller_effect_shapes"].temporary_life_gain_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_public_life_gain:invalid:{exc}')
    mods["_turn_damage_value_requirements"](program, required, blockers)
    try:required.update(mods["_m2_rules_target_library_shuffle"].target_shuffle_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_target_library_shuffle:invalid:{exc}')
    try:required.update(mods["_m2_rules_permanent_subtype_hand_queries"].permanent_subtype_hand_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_permanent_subtype_hand:invalid:{exc}')
    try:required.update(mods["_m2_source_prevention"].source_block_combat_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_source_block_combat:invalid:{exc}')
    try:required.update(mods["_m2_rules_target_all_counter_removal"].target_all_counter_variant_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_target_all_counter_variant:invalid:{exc}')
    try:required.update(mods["_m2_rules_chosen_counter_removal"].chosen_counter_removal_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_chosen_counter_removal:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_conditional_target_preparation"].conditional_preparation_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_conditional_target_preparation:invalid:{exc}')
    try:
        required.update(mods["_m2_reciprocal_power_damage"].reciprocal_power_damage_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_reciprocal_power_damage:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_counter_spell_suspend"].counter_suspend_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_counter_suspend:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_counter_spelljack"].counter_spelljack_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_counter_spelljack:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_stack_counter_followup"].stack_counter_followup_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_stack_counter_followup:invalid:{exc}")
    mods["_fixed_damage_value_runtime_requirements"](program, required, blockers)
    try:
        required.update(mods["_m2_rules_multikicker_target_shapes"].program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_multikicker_targets:invalid:{exc}")
    try:
        required.update(mods["next_turn_effect_dependencies"](program.effects))
    except ValueError as exc:
        blockers.add(f"runtime_next_turn_duration:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_grouped_tapped_merfolk"].runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_grouped_tap:invalid:{exc}")
    try:
        required.update(mods["_m2_source_tap_effect"].source_tap_effect_dependencies(program.effects))
        required.update(mods["_m2_rules_tap_state_capability_shapes"].untap_runtime_dependencies(program))
    except ValueError as exc:
        blockers.add(f"runtime_source_tap_duration:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_casting_public_conditions"].self_public_condition_dependencies((program.handlers, program.cost_schema)))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_self_public_condition:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_cast_name_graveyard_returns"].cast_name_graveyard_return_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_typed_result_amount:invalid:{exc}")
    mods["_typed_amount_value_runtime_requirements"](program, values, required, blockers)
    try:
        required.update(mods["_m2_rules_fixed_effect_clause_shapes"].source_characteristic_tap_runtime_dependencies(program))
        required.update(mods["fixed_resolution_characteristics_runtime_dependencies"](program))
        required.update(mods["temporary_creature_type_runtime_dependencies"](program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_resolution_characteristics:invalid:{exc}")
    try:
        required.update(mods["linked_ability_exile_runtime_dependencies"](program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_linked_ability_exile:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_delayed_draw_capability_shapes"].turn_creature_cast_draw_runtime_dependencies(program))
        required.update(mods["_m2_rules_next_creature_cast_entry"].next_creature_cast_entry_runtime_dependencies(program))
        required.update(mods["_m2_rules_same_turn_life_gain_loss"].runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_turn_creature_cast_draw:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_exile_count_reveal"].immediate_program_dependencies(program))
    except (KeyError, ValueError, TypeError) as exc:
        blockers.add(f"runtime_immediate_exile_count_reveal:invalid:{exc}")
    if program.provenance.get("template_id") == mods["_m2_rules_exile_count_reveal"].TEMPLATE or any(mods["_m2_rules_exile_count_reveal"].FIELD in e for e in program.effects):
        if not mods["_m2_rules_exile_count_reveal"].closed(program):
            blockers.add("runtime_exile_count_reveal:invalid")
        required.update(mods["_m2_rules_exile_count_reveal"].DEPS)

    try:
        required.update(mods["_m2_rules_delayed_land_untap"].delayed_land_untap_runtime_dependencies(program))
    except ValueError as exc:
        blockers.add(f"runtime_delayed_land_untap:invalid:{exc}")
    try:
        required.update(mods["fixed_target_color_runtime_dependencies"](program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_fixed_target_color:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_defender_permission_effect"].temporary_defender_permission_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_defender_permission:invalid:{exc}")

    try:
        cast_x_capabilities = mods["cast_x_runtime_dependencies"](values)
        if mods["_m2_query_effect_amount_model"].CAST_X_HALF_LIFE_DRAW_CAPABILITY in cast_x_capabilities:
            mods["_m2_rules_cast_x_half_life_draw"].validate_cast_x_half_life_draw_program(program)
        required.update(cast_x_capabilities)
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_cast_x_amount:invalid:{exc}")
    return required, blockers


def collect_declaration_rule_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    """Aggregate independent declaration owners without changing their diagnostics."""
    from ..rules.extra_turn_shapes import turn_reversal_runtime_dependencies
    from ..rules import nontoken_entry_copy, source_death_named_counters
    from ..semantic_choices.sector_selection import sector_program_dependencies

    mods["_m1_event_subscription_requirements"].collect_bound_result_runtime_requirements(program, required, blockers)

    for resolver, label in (
        (turn_reversal_runtime_dependencies, "turn_direction"),
        (sector_program_dependencies, "sector_loyalty"),
        (nontoken_entry_copy.runtime_dependencies, "nontoken_entry_copy"),
        (source_death_named_counters.runtime_dependencies, "source_death_named_counters"),
        *mods["_m1_turn_result_requirements"].turn_result_runtime_resolvers(),
        (mods["_m2_declaration_condition_runtime"].defending_player_rad_block_dependencies, "defending_player_rad_block"),
        (mods["source_block_pair_runtime_dependencies"], 'source_block_pair'),
        (mods["_m2_rules_temporary_declaration_restrictions"].source_controlled_block_program_dependencies, 'source_controlled_block'),
        (mods["_m2_rules_counter_placement_blocking"].counter_placement_blocking_program_dependencies, "counter_placement_blocking"),
        (mods["_m2_rules_time_travel"].time_travel_program_dependencies, "time_travel"),
        (mods["_m2_rules_controlled_arrival_proliferate"].controlled_arrival_proliferate_program_dependencies, "controlled_arrival_proliferate"),
        (mods["_m2_rules_echo_capability_shapes"].discard_echo_runtime_dependencies, "discard_echo"),
        (mods["_m2_rules_source_counter_reflexive"].source_counter_reflexive_runtime_dependencies, 'source_counter_reflexive'),
        (mods["_m2_rules_third_resolved_source_trigger"].third_source_trigger_runtime_dependencies, 'third_source_trigger'),
        (mods["_m2_rules_attack_counter_unblockable"].attack_counter_unblockable_runtime_dependencies, 'attack_counter_unblockable'),
        (mods["fixed_blocker_runtime_dependencies"], 'fixed_blocker'),
        (mods["_m2_rules_match_outcome_restrictions"].match_outcome_restriction_runtime_dependencies, "match_outcome_restriction"),
        (mods["_m2_semantic_runtime_untap_steps"].static_extra_turn_skip_dependencies, "static_extra_turn_skip"),
        (mods["_m2_rules_equipped_planeswalker"].equipped_damage_runtime_dependencies, "equipped_planeswalker_combat_loyalty"),
        (mods["_m2_rules_equipment_unattach_protection"].equipment_unattach_protection_runtime_dependencies, "equipment_unattachment_protection"),
        (mods["_m2_rules_loyalty_attachment"].loyalty_attachment_runtime_dependencies, "loyalty_attachment"),
        (mods["_m2_rules_transform_opponent_win"].victory_runtime_dependencies, "upkeep_game_win"),
        (mods["_m2_rules_variable_library_selection_shapes"].devotion_library_win_runtime_dependencies, "devotion_library_win"),
        (mods["_m2_rules_variable_library_selection_shapes"].combat_damage_creature_land_runtime_dependencies, "combat_damage_creature_land"),
        (mods["_m2_rules_variable_library_selection_shapes"].kicked_land_count_selection_runtime_dependencies, "kicked_land_count_selection"),
        (mods["_m2_rules_temporary_all_blockers"].temporary_all_blocker_runtime_dependencies, 'temporary_all_blocker'),
        (mods["_m2_rules_temporary_attack_requirements"].temporary_attack_requirement_runtime_dependencies, 'temporary_attack_requirement'),
        (mods["_m2_rules_temporary_attack_requirements"].created_token_combat_attack_program_dependencies, "created_token_combat_attack_requirement"),
        (mods["_m2_rules_next_turn_attack_restrictions"].directional_attack_runtime_dependencies, 'directional_attack_restriction'),
        (mods["_m2_rules_temporary_attack_requirements"].goad_chapter_program_dependencies, 'goad_chapter'),
        (mods["_m2_rules_fixed_effect_clause_shapes"].shared_damage_attack_runtime_dependencies, "shared_damage_attack_requirement"),
        (mods["_m2_rules_fixed_effect_clause_shapes"].ordered_explore_runtime_dependencies, "ordered_source_explore"),
        (mods["_m2_rules_linked_entry_opponent"].linked_entry_opponent_runtime_dependencies, "linked_entry_opponent"),
        (mods["_m2_linked_card_type"].linked_card_type_protection_runtime_dependencies, "linked_card_type_protection"),
        (mods["_m2_rules_chosen_color_target_shapes"].linked_color_protection_runtime_dependencies, "linked_color_protection"),
        (mods["_m2_rules_chosen_counter_placement"].chosen_counter_placement_program_dependencies, "chosen_counter_placement"),
        (mods["_m2_rules_controlled_attachment_batch"].controlled_attachment_set_runtime_dependencies, "controlled_attachment_set"),
        (mods["_m2_rules_creature_stat_counter_set"].other_creature_stat_counter_runtime_dependencies, "other_creature_stat_counter_set"),
        (mods["_m2_rules_captured_draw_keyword_grant"].captured_draw_keyword_grant_program_dependencies, "captured_draw_keyword_grant"),
        (mods["_m2_maximum_hand_size"].linked_maximum_runtime_dependencies, "linked_player_maximum"),
        (mods["_attached_subtype_otherwise_runtime_dependencies"], "attached_subtype_otherwise"),
        (mods["_fixed_keywords_and_color_protection_runtime_dependencies"], "fixed_keywords_and_color_protection"),
        (mods["_m2_rules_nonhuman_undying_anthem"].nonhuman_undying_anthem_runtime_dependencies, "nonhuman_undying_anthem"),
        (mods["_m2_rules_opponent_blight"].opponent_blight_program_dependencies, "opponent_blight"),
        (mods["_turn_source_enchantment_creature_keywords_runtime_dependencies"], "turn_source_enchantment_creature_keywords"),
        (mods["_controller_player_and_permanent_hexproof_runtime_dependencies"], "controller_player_and_permanent_hexproof"),
        (mods["_controller_turn_player_and_source_hexproof_runtime_dependencies"], "controller_turn_player_and_source_hexproof"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f'runtime_{label}:invalid:{exc}')


def collect_dynamic_reference_requirements(program: Any, mods: Mapping[str, Any]):
    """Gather announced targets, live dealer references and public query minima."""
    required = set()
    blockers = set()

    try:
        required.update(mods["_m2_rules_damage_capability_shapes"].dealt_damage_life_gain_runtime_dependencies(program))
        required.update(mods["_m2_rules_excess_damage_treasure"].excess_treasure_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_dealt_life_gain:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_experience_results"].experience_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_experience_results:invalid:{exc}")
    for name, resolver in (
        ("owned_graveyard_quest_counter", mods["_m2_rules_optional_counter_capability_shapes"].owned_graveyard_quest_counter_runtime_dependencies),
        ("controlled_combat_quest_counter", mods["_m2_rules_optional_counter_capability_shapes"].controlled_combat_quest_counter_runtime_dependencies),
        ("opponent_end_step_zero_life_counter", mods["_m2_rules_opponent_end_step_zero_life_counter"].program_dependencies),
    ):
        try:
            required.update(resolver(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{name}:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_target_creature_power_results"].target_creature_power_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_target_creature_power:invalid:{exc}')
    try:required.update(mods["_m2_rules_cumulative_graveyard_upkeep"].cumulative_graveyard_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_graveyard_upkeep:invalid:{exc}')
    try:required.update(mods["_m2_rules_attachment_source_return"].attachment_source_return_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:blockers.add(f'runtime_attachment_source_return:invalid:{exc}')
    try:required.update(mods["_m2_rules_cumulative_effect_cost_upkeep"].cumulative_effect_cost_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_upkeep_effect_cost:invalid:{exc}')
    try:required.update(mods["_m2_rules_cumulative_alternative_mana_upkeep"].cumulative_alternative_mana_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_alternative_mana_upkeep:invalid:{exc}')
    try:required.update(mods["_m2_rules_cumulative_counter_upkeep"].cumulative_counter_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_cumulative_counter_upkeep:invalid:{exc}')
    try:required.update(mods["_m2_rules_cumulative_object_upkeep"].cumulative_object_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_cumulative_object_upkeep:invalid:{exc}')
    try:required.update(mods["_m2_rules_source_counter_cast_value"].source_counter_cast_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_source_counter_cast:invalid:{exc}')
    try: required.update(mods["_m2_rules_event_outcome_shapes"].event_outcome_runtime_dependencies(program))
    except (TypeError,ValueError) as exc: blockers.add(f'runtime_event_outcome:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_stack_target_change_shapes"].single_stack_target_change_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_stack_target_change:invalid:{exc}')
    try:required.update(mods["_m2_rules_stack_spell_copy_shapes"].qualified_stack_copy_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_qualified_stack_copy:invalid:{exc}')

    for owner, resolver in (
        ("defender_land_reveal", mods["_m2_rules_defender_land_reveal"].program_dependencies),
        ("defending_player_top_exile", mods["_m2_rules_defending_player_top_exile"].defending_player_top_exile_program_dependencies),
        ("land_entry_top_exile", mods["_m2_rules_land_entry_library_exile"].land_entry_top_exile_program_dependencies),
        ("combat_damage_library_access", mods["_m2_rules_combat_damage_library_access"].combat_damage_library_program_dependencies),
        ("shuffled_top_free_play", mods["_m2_rules_impulse_access_capability_shapes"].shuffled_top_free_play_runtime_dependencies),
        ("fixed_loyalty_spell_result", mods["_m2_rules_loyalty_spell_results"].loyalty_spell_result_runtime_dependencies),
        ("additional_loyalty_permission", mods["_m2_rules_loyalty_permission_programs"].additional_loyalty_program_dependencies),
    ):
        try:
            required.update(resolver(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{owner}:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_targeted_opponent_library_top"].opponent_top_exile_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_opponent_top_exile:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_fixed_counter_movement"].fixed_counter_movement_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_fixed_counter_movement:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_departure_counter_transfer"].departure_counter_transfer_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_departure_counter_transfer:invalid:{exc}")
    try:
        required.update(mods["announced_target_runtime_dependencies"](program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_target_count:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_fixed_controller_effect_shapes"].player_history_life_loss_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_player_history:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_event_damage_sources"].event_damage_source_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_event_damage_source:invalid:{exc}')
    try:
        required.update(mods["object_query_capabilities"]((program.effects,program.handlers,program.target_schema)))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_query:invalid:{exc}')
    return required, blockers


def collect_player_quantity_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    try:
        required.update(mods["_m2_rules_query_bound_library_search"].source_death_power_search_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_source_death_power_search:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_black_devotion_library_search"].black_devotion_search_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_black_devotion_search:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_controlled_land_mana_value_search"].controlled_land_mana_value_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_controlled_land_mana_value_search:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_library_search_rules"].repeat_plains_search_program_dependencies(program))
        required.update(mods["_m2_semantic_choices_land_surplus"].dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_repeat_plains_search:invalid:{exc}")
    """Validate independently bound public player quantities and their frames."""
    for resolver,label in ((mods["_m2_rules_current_life_effect_amounts"].current_life_program_dependencies,'current_life'),
            (mods["_m2_rules_opponent_draw_result"].opponent_draw_dependencies, 'distinct_opponent_draw'),
            (mods["_m2_rules_owned_commander_amount"].owned_commander_amount_runtime_dependencies, 'owned_commander_amount'),
            (mods["_m2_semantic_runtime_self_entry_counters"].typed_dynamic_entry_counter_runtime_dependencies, 'typed_dynamic_entry_counter'),
            (mods["_m2_rules_source_charge_life_totals"].source_charge_life_program_dependencies, 'source_charge_life_total'),
            (mods["_m2_rules_turn_life_loss_recovery"].turn_life_loss_program_dependencies,'turn_life_loss'),
            (mods["_m2_rules_target_player_query_amounts"].target_player_query_program_dependencies,'target_player_query'),
            (mods["_m2_rules_per_player_query_life"].per_player_query_life_program_dependencies,'per_player_query_life'),
            (mods["target_hand_count_runtime_dependencies"],'target_hand_count')):
        try:required.update(resolver(program))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_{label}:invalid:{exc}')


def collect_temporary_player_rule_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    try:
        required.update(mods["_m2_rules_turn_retained_resolution_mana"].fight_excess_red_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_fight_excess_red:invalid:{exc}")


    required.update(mods["qualified_hexproof_runtime_dependencies"](program))
    try:
        required.update(mods["_m2_draw_redirect_model"].temporary_draw_redirect_runtime_dependencies(program))
        required.update(mods["_m2_rules_next_draw_replacement_shapes"].next_draw_replacement_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_temporary_draw_redirect:invalid:{exc}")
    try:
        required.update(mods["temporary_cast_runtime_dependencies"](program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_temporary_cast_restriction:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_next_spell_payment"].turn_color_spell_protection_runtime_dependencies(program))
        required.update(mods["_m2_rules_next_spell_payment"].turn_spell_source_color_protection_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_turn_color_spell_protection:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_turn_creature_target_prohibition"].turn_creature_target_prohibition_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_turn_creature_target_prohibition:invalid:{exc}")


def collect_action_permission_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    for resolver, label in (
        (mods["_m2_semantic_runtime_action_permissions"].qualified_library_top_runtime_dependencies, "qualified_library_top"),
        (mods["_m2_rules_library_order_shapes"].paid_private_top_cycle_runtime_dependencies, "paid_private_top_cycle"),
        (mods["_m2_rules_library_order_shapes"].announced_top_order_runtime_dependencies, "announced_top_order"),
        (mods["_m2_rules_controller_hand_exile"].controller_hand_exile_program_dependencies, "controller_hand_exile"),
        (mods["_m2_kicker"].positive_generic_kicker_runtime_dependencies, "positive_generic_kicker"),
        (mods["_m2_rules_player_capped_land_reveal"].player_capped_land_reveal_runtime_dependencies, "player_capped_land_reveal"),
        (mods["_m2_semantic_runtime_mana_spending"].tap_mana_multiplier_runtime_dependencies, "tap_mana_multiplier"),
        (mods["_m2_rules_exert"].guarded_exert_runtime_dependencies, "guarded_exert"),
        (mods["_m2_rules_exert"].other_creature_extra_combat_runtime_dependencies, "other_creature_extra_combat"),
        (mods["_m2_extra_combat_model"].protected_goad_runtime_dependencies, "protected_goad_combat"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


def collect_battlefield_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    for resolve, label in (
        (mods["_m2_rules_prevention_component_shapes"].other_creature_counter_prevention_runtime_dependencies, "other_creature_prevention_counters"),
        (mods["_m2_rules_hideaway_library"].hideaway_selection_program_dependencies, "hideaway_selection"),
        (mods["_m2_rules_hideaway_play"].hideaway_play_program_dependencies, "hideaway_play"),
        (mods["_m2_rules_die_roll_library_depth"].die_library_depth_runtime_dependencies, "die_library_depth"),
        (mods["_m2_rules_temporary_ability_grant"].combat_prevention_draw_runtime_dependencies, "combat_prevention_draw"),
        (mods["_m2_rules_source_counter_kind_draw"].source_counter_kind_draw_runtime_dependencies, "source_counter_kind_draw"),
        (mods["_m2_rules_departing_x_reflexive"].program_dependencies, "departure_x_reflexive"),
        (mods["_m2_rules_name_stickers"].program_dependencies, "source_entry_name_sticker"),
        (mods["_m2_resolving_cast_budget_model"].program_dependencies, "budgeted_hand_graveyard_cast"),
        (mods["_m2_rules_source_mutation_damage"].source_mutation_damage_runtime_dependencies, "source_mutation_damage"),
        (mods["_m2_rules_token_creation_capability_shapes"].post_entry_copy_grant_runtime_dependencies, "post_entry_copy_grant"),
        (mods["_m2_rules_paid_entrant_artifact_copy"].paid_entrant_artifact_copy_program_dependencies, "paid_entrant_artifact_copy"),
        (mods["_m2_rules_temporary_ability_grant"].temporary_combat_draw_unblockable_runtime_dependencies, "temporary_combat_draw_unblockable"),
        (mods["_m2_rules_temporary_ability_grant"].power_bounded_combat_draw_runtime_dependencies, "power_bounded_combat_draw"),
        (mods["_m2_rules_temporary_ability_grant"].indestructible_damage_counters_runtime_dependencies, "indestructible_damage_counters"),
        (mods["_m2_rules_temporary_ability_grant"].temporary_combat_firebending_runtime_dependencies, "temporary_combat_firebending"),
        (mods["_m2_rules_untap_tap_damage_grant"].untap_tap_damage_program_dependencies, "untap_tap_damage_grant"),
        (mods["_m2_semantic_runtime_target_requirements"].flagbearer_requirement_dependencies, "flagbearer_requirement"),
        (mods["_m2_rules_activation_battlefield_grants"].battlefield_grant_runtime_dependencies, "battlefield_activation_grants"),
        (mods["_m2_end_combat_counterpart_runtime"].end_combat_counterpart_runtime_dependencies, "end_combat_counterpart"),
        (mods["_m2_rules_graveyard_aura_entry"].graveyard_aura_entry_runtime_dependencies, "graveyard_aura_entry"),
        (mods["_m1_impending"].impending_program_dependencies, "impending"),
        (mods["_m2_rules_damage_capability_shapes"].noncombat_prevention_life_runtime_dependencies, "static_noncombat_prevention_life"),
        (mods["_m2_rules_damage_capability_shapes"].half_damage_prevention_runtime_dependencies, "half_damage_prevention"),
        (mods["_m2_rules_damage_capability_shapes"].controller_damage_result_life_floor_runtime_dependencies, "controller_damage_result_life_floor"),
        (mods["_m2_rules_turn_match_outcome_protection"].turn_match_outcome_runtime_dependencies, "turn_match_outcome_protection"),
        (mods["_m2_semantic_runtime_battlefield_cascade_grants"].first_exile_cascade_runtime_dependencies, "first_exile_cascade"),
        (mods["_m2_semantic_runtime_battlefield_cascade_grants"].first_treasure_cascade_runtime_dependencies, "first_treasure_cascade"),
        (mods["_m2_semantic_runtime_static_cast_rules"].controller_spell_split_second_dependencies, "controller_spell_split_second"),
        (mods["_m2_rules_all_player_turn_rules"].all_player_turn_rule_runtime_dependencies, "all_player_turn_rules"),
        (mods["_m2_rules_main_phase_creature_cohort"].creature_cohort_addendum_program_dependencies, "main_phase_creature_cohort"),
        (mods["_m2_rules_live_modifier_quantities"].controller_turn_life_loss_modifier_runtime_dependencies, "controller_turn_life_loss_modifier"),
        (mods["_m2_rules_damage_capability_shapes"].source_relative_damage_runtime_dependencies, "source_relative_damage"),
        (mods["_m2_rules_finite_damage_redirection"].finite_damage_redirection_runtime_dependencies, "finite_damage_redirection"),
        (mods["_m2_rules_controller_damage_redirection"].redirection_program_dependencies, "controller_damage_redirection"),
        (mods["_m2_rules_grantor_damage_redirection"].grantor_redirect_activation_dependencies, "grantor_redirection"),
        (mods["_m2_rules_chosen_damage_redirection"].chosen_damage_redirection_runtime_dependencies, "chosen_damage_redirection"),
        (mods["_m2_rules_random_hand_exile_cast"].runtime_dependencies, "random_hand_exile_cast"),
        (mods["_m2_semantic_runtime_random_hand_look"].random_hand_look_runtime_dependencies, "random_hand_look"),
        (mods["_m2_semantic_runtime_announced_unblockable_power"].announced_unblockable_power2_runtime_dependencies, "announced_unblockable_power2"),
        (mods["_m2_semantic_runtime_damage_and_controller_draw_x"].damage_and_draw_x_runtime_dependencies, "damage_and_draw_x"),
        (mods["_m2_semantic_runtime_turn_graveyard_loss"].turn_graveyard_loss_runtime_dependencies, "turn_graveyard_loss"),
        (mods["_m2_semantic_runtime_goad_draw_mana"].goad_draw_add_red_runtime_dependencies, "goad_draw_add_red"),
        (mods["_m2_semantic_runtime_roll_d4_treasure_pass_right"].roll_d4_treasures_pass_right_runtime_dependencies, "roll_d4_treasures_pass_right"),
        (mods["_m2_semantic_runtime_target_become_prepared"].target_become_prepared_runtime_dependencies, "target_become_prepared"),
        (mods["_m2_semantic_runtime_multi_zone_artifact_copy"].multi_zone_artifact_copy_runtime_dependencies, "multi_zone_artifact_copy"),
        (mods["_m2_semantic_runtime_ghost_vacuum"].ghost_vacuum_runtime_dependencies, "ghost_vacuum"),
        (mods["_m2_semantic_runtime_mass_sacrifice_reanimate_prior"].mass_sac_reanimate_prior_runtime_dependencies, "mass_sac_reanimate_prior"),
        (mods["_m2_semantic_runtime_graveyard_adventure"].graveyard_adventure_runtime_dependencies, "graveyard_adventure"),
        (mods["_m2_rules_qualified_destruction"].combat_damaged_controller_destruction_runtime_dependencies, "combat_damaged_controller_destruction"),
        (mods["_m2_rules_die_roll_draw"].die_draw_hand_size_runtime_dependencies, "single_d20_draw_hand_size"),
        (mods["_m2_rules_die_roll_token_count"].die_token_count_runtime_dependencies, "die_token_count"),
        (mods["_m2_rules_rolled_graveyard_reanimation"].die_graveyard_reanimation_runtime_dependencies, "die_graveyard_reanimation"),
        (mods["_m2_rules_rolled_combat_counters"].die_counter_result_runtime_dependencies, "die_counter_result"),
        (mods["_m2_rules_targeted_attack_die_copy"].targeted_attack_die_copy_dependencies, "targeted_attack_die_copy"),
        (mods["_m2_rules_random_opponent_damage"].random_opponent_damage_runtime_dependencies, "random_opponent_damage"),
        (mods["_m2_rules_random_activation_target"].random_activation_target_runtime_dependencies, "random_activation_target"),
        (mods["_m2_rules_current_combat_blocker_count"].current_blocker_bonus_runtime_dependencies, "source_current_blocker_count"),
        (mods["_m2_rules_defending_land_power_pump"].defending_land_power_pump_runtime_dependencies, "defending_land_power_pump"),
        (mods["_m2_rules_source_power_self_counters"].runtime_dependencies, "source_power_self_counters"),
        (mods["_m2_rules_characteristic_life_exchange"].characteristic_life_exchange_program_dependencies, "characteristic_life_exchange"),
        (mods["_m2_rules_player_life_exchange"].player_life_exchange_runtime_dependencies, "player_life_exchange"),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")
