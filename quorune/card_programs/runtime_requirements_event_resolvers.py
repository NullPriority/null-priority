"""Event, target-shape, and affected-player runtime requirement resolvers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
def collect_affected_player_choice_requirements(program: Any, mods: Mapping[str, Any]):
    required, blockers = set(), set()
    for resolver, label in (
        (mods["_m2_rules_color_cast_land_counter"].runtime_dependencies, "color_cast_land_counter"),
        (mods["_m2_rules_affected_player_sacrifice_capability_shapes"].source_excluded_sacrifice_runtime_dependencies, "source_exclusion"),
        (mods["_m2_rules_affected_player_sacrifice_capability_shapes"].other_player_sacrifice_runtime_dependencies, "other_player_sacrifice"),
        (mods["_m2_rules_affected_player_sacrifice_capability_shapes"].most_lands_attack_sacrifice_runtime_dependencies, "most_lands_attack_sacrifice"),
        (mods["_m2_rules_affected_player_sacrifice_capability_shapes"].greatest_power_sacrifice_runtime_dependencies, "greatest_power_sacrifice"),
        (mods["_m2_rules_event_player_choice_shapes"].spell_caster_land_return_runtime_dependencies, "spell_caster_land_return"),
        (mods["_m2_rules_event_player_choice_shapes"].upkeep_creature_return_runtime_dependencies, "upkeep_creature_return"),
        (mods["_m2_rules_target_opponent_counter_choice"].target_opponent_counter_choice_runtime_dependencies, "target_opponent_counter_choice"),
        (mods["_m2_rules_source_counter_mill_choice"].source_counter_mill_program_dependencies, "source_counter_mill"),
        (mods["_m2_rules_recipient_counter_damage"].recipient_counter_damage_program_dependencies, "recipient_counter_damage"),
        (mods["_m2_rules_paid_discard_damage"].paid_nonland_damage_program_dependencies, "paid_nonland_discard_damage"),
        (mods["_m2_rules_private_look_land_or_hand"].private_land_hand_program_dependencies, "private_land_hand"),
        (mods["_m2_rules_apnap_type_return"].type_return_program_dependencies, "apnap_type_return"),
        (mods["_m2_rules_linked_landfall_play"].exploration_program_dependencies, "linked_landfall_play"),
        (mods["_m2_rules_repeat_top_hand_life"].repeat_top_hand_life_program_dependencies, "repeat_top_hand_life"),
        (mods["_m2_rules_magecraft_rummage_ordinal"].magecraft_ordinal_program_dependencies, "magecraft_rummage_ordinal"),
        (mods["_m2_rules_token_entry_resolution_ordinal"].program_dependencies, "token_entry_resolution_ordinal"),
        (mods["_m2_rules_landfall_resolution_ordinal"].program_dependencies, "landfall_resolution_ordinal"),
        (mods["_m2_rules_tap_enchanted_unattach_equipment"].program_dependencies, "tap_enchanted_unattach_equipment"),
        (mods["_m2_rules_self_death_exile_reflexive"].program_dependencies, "self_death_exile_reflexive"),
        (mods["_m2_rules_entry_pay_life_counters"].program_dependencies, "entry_pay_life_counters"),
        (mods["_m2_rules_entry_pay_life_counters"].linked_program_dependencies, "linked_entry_life"),
        (mods["_m2_rules_hit_counter_combat_exile"].program_dependencies, "hit_counter_combat_exile"),
        (mods["_m2_rules_end_step_total_toughness"].program_dependencies, "end_step_total_toughness"),
        (mods["_m2_rules_sacrifice_reveal_creature_demon"].program_dependencies, "sacrifice_reveal_creature_demon"),
        (mods["_m2_rules_opponent_upkeep_impulse_draw_replacement"].program_dependencies, "opponent_upkeep_impulse_draw_replacement"),
        (mods["_m2_rules_end_step_sacrifice_reveal_lesser"].program_dependencies, "end_step_sacrifice_reveal_lesser"),
        (mods["_m2_rules_industrial_advancement"].program_dependencies, "industrial_advancement"),
        (mods["_m2_rules_boonweaver_giant"].program_dependencies, "boonweaver_giant"),
        (mods["_m2_rules_sycorax_commander"].program_dependencies, "sycorax_commander"),
        (mods["_m2_rules_cait_sith_fortune_teller"].program_dependencies, "cait_sith_fortune_teller"),
        (mods["_m2_rules_mysterious_stranger"].program_dependencies, "mysterious_stranger"),
        (mods["_m2_rules_player_draw_mana_tax"].program_dependencies, "player_draw_mana_tax"),
        (mods["_m2_rules_etb_mana_spent_return"].program_dependencies, "etb_mana_spent_return"),
        (mods["_m2_rules_noncreature_cast_collection_sacrifice"].program_dependencies, "noncreature_cast_collection_sacrifice"),
        (mods["_m2_rules_draw_step_exile_land_or_free_cast"].program_dependencies, "draw_step_exile_land_or_free_cast"),
        (mods["_m2_rules_linked_exile_counter_reanimate"].program_dependencies, "linked_exile_counter_reanimate"),
        (mods["_m2_rules_keep_three_sacrifice"].keep_three_sacrifice_runtime_dependencies, "keep_three_sacrifice"),
        (mods["_m2_rules_counter_marked_keep"].keep_counter_runtime_dependencies, "counter_marked_keep"),
        (mods["_m2_rules_ordered_type_sacrifice"].ordered_type_sacrifice_program_dependencies, "ordered_type_sacrifice"),
        (mods["_m2_rules_colored_permanent_sacrifice"].all_colored_sacrifice_program_dependencies, "all_colored_sacrifice"),
        (mods["_m2_rules_sacrifice_discard_fallback"].sacrifice_discard_fallback_program_dependencies, "sacrifice_discard_fallback"),
        (mods["_m2_source_maintenance"].mandatory_creature_source_fallback_program_dependencies, "mandatory_creature_source_fallback"),
        (mods["_m2_rules_shared_type_sacrifice"].shared_type_sacrifice_runtime_dependencies, "shared_type_sacrifice"),
        (mods["_m2_rules_shared_return_shapes"].shared_return_program_dependencies, "shared_type_return"),
        (mods["_m2_rules_announced_x_player_rounds"].announced_x_player_rounds_program_dependencies, "announced_x_player_rounds"),
        (mods["_m2_rules_paired_token_creators"].paired_token_program_dependencies, "paired_token_creators"),
        (mods["_m2_rules_cycling_activation_x"].cycling_x_token_program_dependencies, "cycling_x_token"),
        (mods["_m2_rules_die_damage_table"].die_damage_table_runtime_dependencies, "creature_damage_table"),
        (mods["_m2_rules_optional_source_damage"].optional_source_damage_runtime_dependencies, "optional_source_damage"),
        (mods["_m2_rules_optional_targeted_control"].optional_targeted_control_runtime_dependencies, "optional_targeted_control"),
        (mods["_m2_rules_landfall_life_loss_counters"].optional_loss_source_counter_runtime_dependencies, "optional_loss_source_counters"),
        (mods["_m2_rules_opponent_damage_source_sacrifice"].opponent_damage_source_sacrifice_runtime_dependencies, "opponent_damage_source_sacrifice"),
        (mods["_m2_rules_collective_source_damage"].collective_source_damage_runtime_dependencies, "collective_source_damage"),
        (mods["_m2_rules_cast_trigger_life_payment"].cast_trigger_life_payment_runtime_dependencies, "cast_trigger_life_payment"),
        (mods["_m2_fixed_token_production"].announced_populate_runtime_dependencies, "announced_populate"),
        (mods["_m2_rules_token_creation_capability_shapes"].source_bound_populate_runtime_dependencies, "source_bound_populate"),
        (mods["_m2_rules_token_creation_capability_shapes"].chosen_entry_token_copy_program_dependencies, "chosen_entry_token_copy"),
        (mods["_m2_token_copy_recipes"].optional_controlled_token_copy_runtime_dependencies, "optional_controlled_token_copy"),
        (mods["_m2_rules_protected_attack_payments"].protected_attack_payment_runtime_dependencies, "protected_attack_payment"),
        (mods["_m2_rules_opponent_discard_results"].opponent_discard_runtime_dependencies, "opponent_effect_discard"),
        (mods["_m2_rules_selected_discard_draw"].selected_discard_draw_program_dependencies, "selected_discard_draw"),
        (mods["_m2_rules_watched_combat_draw"].watched_combat_draw_program_dependencies, "watched_combat_draw"),
        (mods["_m2_rules_entry_and_death_characteristics"].death_enchantment_return_runtime_dependencies, "death_enchantment_return"),
        (mods["_m2_rules_entry_and_death_characteristics"].creature_entry_pump_runtime_dependencies, "creature_entry_pump"),
        (mods["_m2_rules_announced_token_sweep"].token_sweep_program_dependencies, "cast_x_token_sweep"),
        (mods["_m2_rules_controlled_combat_tokens"].controlled_combat_token_program_dependencies, "controlled_combat_token"),
        (mods["_m2_rules_controlled_combat_monarch"].controlled_combat_monarch_program_dependencies, "controlled_combat_monarch"),
        (mods["_m2_rules_target_graveyard_escape"].target_graveyard_escape_runtime_dependencies, "target_graveyard_escape"),
        (mods["_m2_rules_phase_occurrence_shapes"].phase_in_token_runtime_dependencies, "phase_in_token"),
        (mods["_m2_rules_target_graveyard_flashback"].target_graveyard_flashback_runtime_dependencies, "target_graveyard_flashback"),
        (mods["_m2_rules_target_graveyard_flashback"].graveyard_flashback_set_runtime_dependencies, "graveyard_flashback_set"),
        (mods["_m2_rules_opponents_graveyards_exile_cast"].exile_pool_runtime_dependencies, "opponents_graveyard_exile_cast"),
        (mods["_m2_rules_owned_graveyard_turn_play"].graveyard_turn_play_runtime_dependencies, "owned_graveyard_turn_play"),
        (mods["_m2_zone_devour"].devour_entry_result_runtime_dependencies, "devour_entry_result"),
        (mods["_m2_semantic_runtime_self_entry_counters"].entry_counter_transfer_runtime_dependencies, "entry_counter_transfer"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")
    return required, blockers


def collect_target_shape_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    try:
        required.update(mods["_m2_rules_conditional_artifact_results"].conditional_target_branch_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_emblem_artifact_animation:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_chosen_attack_turn"].chosen_attack_turn_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_attack_turn:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_selected_opponent_creature_tokens"].opponent_creature_token_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_selected_opponent_creature_tokens:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_announced_x_modal"].announced_x_modal_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_announced_x_modal:invalid:{exc}")
    for resolve, label in (
        (mods["_m2_rules_fixed_target_sequence_shapes"].extended_fixed_target_sequence_runtime_dependencies, "extended_fixed_target_sequence"),
        (mods["_m2_rules_controller_graveyard_mana_targets"].controller_graveyard_mana_program_dependencies, "controller_graveyard_mana_target"),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_creature_power_damage_capability_shapes"].target_power_damage_cohort_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_power_damage:invalid:{exc}")

    for resolve, label in ((mods["_m2_rules_linked_graveyard_aura"].linked_graveyard_aura_program_dependencies, "linked_graveyard_aura"),
                           (mods["_m2_rules_creature_power_damage_capability_shapes"].trample_bite_program_dependencies, "trample_bite")):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


    try:
        required.update(mods["_m2_rules_library_result_capability_shapes"].public_search_split_runtime_dependencies(program))
        required.update(mods["_m2_rules_linked_enchantment_entry"].linked_enchantment_entry_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_public_search_split:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_artifact_sacrifice_return"].artifact_sacrifice_return_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_artifact_sacrifice_return:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_planar_vote"].runtime(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_planar_vote:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_fame_fortune_choices"].fame_fortune_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_fame_fortune:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_artifact_destruction_life"].artifact_destruction_life_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_artifact_destruction_life:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_stack_controller_life_loss"].program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_stack_controller_life_loss:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_destroyed_creature_toughness_life"].optional_destroyed_creature_toughness_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroyed_creature_toughness:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_destroy_nonbasic_land_damage"].destroy_nonbasic_land_damage_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_nonbasic_land_damage:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_destroy_other_died_draw"].destroy_other_died_draw_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_other_died_draw:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_destroy_subtype_toughness_life"].destroy_subtype_toughness_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_subtype_toughness:invalid:{exc}")
    try:
        from ..rules.destruction_result_model import conditional_subtype_exile_program_dependencies
        required.update(conditional_subtype_exile_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_conditional_subtype_exile:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_linked_death_token_copy"].linked_death_token_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_linked_death_token_copy:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_linked_death_token_copy"].source_death_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_source_death_copy:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_destroyed_creature_copy"].destroyed_creature_copy_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroyed_creature_copy:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_nonbasic_land_source_untap"].nonbasic_land_source_untap_program_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_nonbasic_target_source_untap:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_announced_destruction_controller_tokens"].announced_destruction_controller_token_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_announced_destruction_controller_tokens:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_artifact_destruction_treasure"].artifact_destruction_treasure_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_artifact_destruction_treasure:invalid:{exc}")

    try:
        required.update(mods["_m2_rules_target_controller_library_reveal"].target_controller_library_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_controller_library_reveal:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_block_capacity_effect"].required_block_capacity_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_required_block_capacity:invalid:{exc}')
    try:required.update(mods["_m2_rules_compound_target_sets"].optional_destroy_roles_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_optional_destroy_roles:invalid:{exc}')

    mods["_m2_rules_permanent_predicate_capability_shapes"].collect_fixed_permanent_target_runtime_requirements(program, required, blockers)
    try:required.update(mods["_m2_rules_spell_owner_targets"].spell_owner_target_dependencies(getattr(program,'target_schema',None)))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_spell_owner_target:invalid:{exc}')
    try:required.update(mods["_m2_rules_aura_attachment_targets"].aura_attachment_destruction_dependencies(program.effects, program.target_schema))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_aura_attachment_target:invalid:{exc}')


def scheduled_and_day_night_dependencies(program: Any, mods: Mapping[str, Any]):
    return (*mods["_m2_rules_scheduled_player_shapes"].scheduled_player_departure_runtime_dependencies(program),
            *mods["_m2_day_night_model"].day_night_toggle_runtime_dependencies(program))


def collect_source_event_requirements(program: Any, required: set[str], blockers: set[str], mods: Mapping[str, Any]):
    from ..rules.suspended_time_triggers import runtime_dependencies as suspended_time_dependencies

    try:
        required.update(suspended_time_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_suspended_time:invalid:{exc}")
    from ..rules.eminence_event_sources import runtime_dependencies as eminence_event_dependencies
    from ..rules.goad_capability_shapes import goaded_damage_treasure_dependencies

    try:
        required.update(eminence_event_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_eminence_event:invalid:{exc}")

    try:
        required.update(goaded_damage_treasure_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_goaded_damage_treasure:invalid:{exc}")
    try:
        required.update(mods["_m2_rules_extra_turn_shapes"].compensated_turn_control_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_compensated_turn_control:invalid:{exc}")
    from ..rules.tribal_combat_hit_triggers import runtime_dependencies as tribal_hit_dependencies

    try:
        required.update(tribal_hit_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_tribal_combat_hit:invalid:{exc}")
    try:required.update(mods["_m2_rules_token_creation_capability_shapes"].entry_x_program_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_entry_x_amount:invalid:{exc}')
    try:
        required.update(mods["_m2_rules_role_token_shapes"].shared_royal_target_runtime_dependencies(program))
        required.update(mods["_m2_rules_role_token_shapes"].shared_monster_target_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f'runtime_shared_role_target:invalid:{exc}')
    try:required.update(mods["_m2_ravenous_model"].ravenous_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_ravenous:invalid:{exc}')
    try:required.update(mods["_m2_rules_source_sacrifice_shapes"].fixed_source_sacrifice_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_source_sacrifice:invalid:{exc}')
    try:required.update(mods["_m2_rules_referenced_damage_shapes"].referenced_damage_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_referenced_damage:invalid:{exc}')
    try:required.update(mods["_m2_rules_graveyard_self_return"].graveyard_self_return_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_graveyard_source_return:invalid:{exc}')


def reflexive_and_cast_event_queries(program: Any, mods: Mapping[str, Any]):
    return (
        (mods["_m2_rules_reflexive_payment_shapes"].reflexive_payment_runtime_dependencies,program,'reflexive_payment'),
        (mods["_m2_rules_token_creation_reflexive"].token_creation_reflexive_runtime_dependencies,program,'token_creation_reflexive'),
        (mods["_m2_rules_surveil_reflexive"].runtime_dependencies,program,'surveil_return_reflexive'),
        (mods["_m2_rules_token_creation_reflexive"].empower_jace_runtime_dependencies,program,'empower_jace'),
        (mods["_m2_rules_created_token_counter_shapes"].announced_x_token_wipe_runtime_dependencies,program,'announced_x_created_token_destruction'),
        (mods["_m2_rules_created_token_counter_shapes"].granted_attachment_counter_runtime_dependencies,program,'granted_attack_attachment_counters'),
        (mods["_m2_cast_event_amounts"].cast_mana_value_runtime_dependencies,program,'cast_spell_mana_value'),
        (mods["_m2_rules_event_spell_copy"].cast_copy_runtime_dependencies,program,'event_spell_copy'),
        (mods["_m2_rules_gravestorm"].gravestorm_program_dependencies,program,'gravestorm'),
        (mods["_m2_rules_demonstrate"].demonstrate_program_dependencies,program,'demonstrate'),
        (mods["_m2_rules_ripple"].ripple_program_dependencies,program,'ripple'),
        (mods["_m2_rules_named_card_copy"].program_dependencies,program,'distinct_named_copy'),
        (mods["_m2_rules_casting_spell_mana_payments"].expend_runtime_dependencies,program,'expend'),
    )


def collect_event_query_requirements(program: Any, mods: Mapping[str, Any]):
    """Infer descriptor-owned subscriptions and normalized event queries."""
    required, blockers = mods["_affected_player_choice_runtime_requirements"](program)
    mods["_source_event_runtime_requirements"](program, required, blockers)
    mods["_target_shape_runtime_requirements"](program, required, blockers)
    mods["_normalized_event_condition_requirements"](program, required, blockers)
    for resolver,value,label in (
        (mods["_m2_rules_chosen_creature_departure"].linked_creature_runtime_dependencies,program,'linked_creature_departure'),
        (mods["_m2_public_history_query_model"].public_history_query_dependencies,program.event_condition,'public_history'),
        (mods["_m2_spell_history_ordinal_model"].qualified_spell_ordinal_dependencies,program.event_condition,'qualified_spell_ordinal'),
        (mods["_m2_rules_x_cost_spell_history"].first_x_cost_trigger_dependencies,program.event_condition,'first_x_cost_spell_cast'),
        (mods["_m2_rules_qualified_attacks"].qualified_attack_runtime_dependencies,program,'qualified_attack'),
        (mods["_m2_saddle"].saddle_activation_runtime_dependencies,program,'saddle_activation'),
        (mods["_m2_rules_entry_permanent_results"].entry_animation_runtime_dependencies,program,'entry_animation'),
        (mods["_m2_rules_entry_permanent_results"].entry_destroy_runtime_dependencies,program,'entry_destroy'),
        (mods["_m2_rules_entry_permanent_results"].tapped_entry_untap_runtime_dependencies, program, 'tapped_entry_untap'),
        (mods["_m2_rules_entry_permanent_results"].untapped_entry_tap_runtime_dependencies, program, 'untapped_opponent_entry_tap'),
        (mods["_m2_rules_transform_capability_shapes"].triggered_source_transform_runtime_dependencies,program,'triggered_source_transform'),
        (mods["_m2_rules_subtype_transform"].subtype_transform_runtime_dependencies,program,'fixed_subtype_transform'),
        (mods["_m2_saddle"].saddled_attack_runtime_dependencies,program,'saddled_attack'),
        (mods["_m2_rules_unblocked_attackers"].unblocked_attacker_runtime_dependencies,program,'unblocked_attacker'),
        (mods["_m2_rules_block_characteristics"].qualified_block_runtime_dependencies,program,'qualified_block'),
        (mods["_m2_rules_attack_batches"].qualified_attack_batch_runtime_dependencies,program,'qualified_attack_batch'),
        (mods["_m2_rules_attacked_player_life"].attacked_player_life_runtime_dependencies,program,'attacked_player_life'),
        (mods["_m2_rules_combat_damage_entry_history"].combat_damage_entry_runtime_dependencies,program,'combat_damage_entry_history'),
        (mods["_m2_rules_event_player_result_shapes"].event_player_damage_runtime_dependencies,program,'event_player_damage'),
        (mods["_m2_rules_event_player_result_shapes"].spell_cast_count_life_runtime_dependencies,program,'spell_cast_count_life'),
        (mods["_m2_rules_scheduled_turn_skip_shapes"].scheduled_turn_skip_event_dependencies,program,'scheduled_turn_skip_player'),
        (mods["_m2_rules_self_zone_move_followups"].self_entry_followup_runtime_dependencies,program,'self_entry_followup'),
        (mods["_m2_rules_source_self_entry_counters"].source_self_entry_counter_runtime_dependencies,program,'source_self_entry_counter'),
        (mods["_m2_rules_combat_defending_players"].combat_defending_player_runtime_dependencies,program,'combat_defending_player'),
        (mods["_m2_rules_discard_result_shapes"].event_player_discard_result_runtime_dependencies,program,'event_player_discard_result'),
        (mods["_m2_rules_event_player_result_shapes"].damaged_player_artifact_treasure_runtime_dependencies,program,'damaged_player_artifact_treasures'),
        (mods["_m2_rules_combat_damaged_player_metrics"].program_dependencies, program, 'combat_damaged_player_metric_comparisons'),
        (mods["_m2_rules_combat_return_search"].program_dependencies, program, 'combat_return_search'),
        (mods["_m2_rules_event_player_targets"].event_player_target_runtime_dependencies,program,'event_player_target'),
        (mods["_m2_rules_per_player_target_sets"].per_player_target_runtime_dependencies,program,'per_player_targets'),
        (mods["_m2_rules_reanimation_entry_counters"].reanimation_entry_counter_runtime_dependencies,program,'reanimation_entry_counters'),
        (mods["_m2_rules_keyword_counter_choice"].reanimation_keyword_counter_choice_runtime_dependencies,program,'keyword_counter_choice'),
        (mods["_m2_rules_all_kind_counter_shapes"].counter_kinds_cast_copy_program_dependencies,program,'counter_kinds_cast_copy'),
        (mods["_m2_rules_eot_subtype_combat_damage"].eot_subtype_combat_damage_runtime_dependencies,program,'eot_subtype_combat_damage'),
        (mods["_m2_compiler_turned_face_up_effects"].source_turned_face_up_runtime_dependencies,program,'source_turned_face_up'),
        (mods["_m2_rules_opponent_ability_sweep"].opponent_ability_sweep_program_dependencies,program,'opponent_ability_sweep'),
        (mods["_m2_rules_alternate_pt_pump"].alternate_pt_pump_program_dependencies,program,'alternate_pt_pump'),
        (mods["_m2_rules_hand_entry_followup"].hand_entry_followup_runtime_dependencies,program,'hand_entry_followup'),
        (mods["_m2_rules_finality_counters"].finality_counter_runtime_dependencies,program,'finality_counter'),
        (mods["_m2_rules_target_set_result_sequences"].target_set_result_sequence_runtime_dependencies,program,'target_set_result_sequence'),
        (mods["_m2_rules_targeted_graveyard_outcomes"].targeted_graveyard_outcome_runtime_dependencies,program,'targeted_graveyard_outcome'),
        (mods["_m2_rules_graveyard_exile_branches"].graveyard_exile_branch_runtime_dependencies,program,'graveyard_exile_branch'),
        (mods["_m2_rules_graveyard_exile_tokens"].graveyard_exile_token_runtime_dependencies,program,'graveyard_exile_token'),
        (mods["_m2_rules_graveyard_exile_type_outcomes"].graveyard_exile_type_outcome_runtime_dependencies,program,'graveyard_exile_type_outcomes'),
        (mods["_m2_rules_linked_death_exile_life"].death_exile_return_runtime_dependencies,program,'linked_death_exile_return'),
        (mods["_m2_rules_target_player_sequences"].target_player_sequence_runtime_dependencies,program,'target_player_sequence'),
        (mods["_m2_rules_convoked_connive"].program_dependencies,program,'convoked_connive'),
        (mods["_m2_rules_stack_controller_payment_shapes"].stack_controller_payment_scope_dependencies,program,'stack_controller_payment_scope'),
        (mods["_m2_rules_fixed_effect_payment_shapes"].fixed_payment_event_player_runtime_dependencies,program,'payment_event_player'),
        (mods["_m2_rules_artifact_search_exchange"].artifact_search_exchange_program_dependencies,program,'artifact_search_exchange'),
        *mods["_reflexive_and_cast_event_queries"](program),
        (mods["_m2_rules_modal_node_capabilities"].modal_event_runtime_dependencies,program,'modal_event'),
        (mods["_m2_rules_fixed_resolution_mana_shapes"].fixed_resolution_mana_runtime_dependencies,program,'fixed_resolution_mana'),
        (mods["_m2_rules_special_node_shapes"].special_result_trigger_runtime_dependencies,program,'special_result_trigger'),
        (mods["_m2_rules_discarded_card_cast"].discarded_card_cast_runtime_dependencies,program,'discarded_card_cast'),
        (mods["_m2_rules_state_triggers"].state_trigger_runtime_dependencies,program,'state_trigger'),
        (mods["_m2_rules_received_damage_events"].received_damage_runtime_dependencies,program,'received_damage'),
        (mods["_m2_rules_designation_events"].designation_event_runtime_dependencies,program,'designation_event'),
        (mods["_m2_rules_room_unlock"].room_runtime_dependencies,program,'room'),
        (mods["_m2_source_entry_cast_information"].source_entry_cast_program_dependencies,program,'source_entry_cast'),
        (mods["_m2_rules_tribute"].tribute_condition_dependencies,program,'tribute_entry'),
        (mods["_m2_rules_graveyard_return_choices"].graveyard_return_choice_runtime_dependencies,program,'graveyard_return_choice'),
        (mods["_m2_rules_targeted_graveyard_exile"].targeted_graveyard_exile_runtime_dependencies,program,'targeted_graveyard_exile'),
        (mods["_scheduled_and_day_night_runtime_dependencies"],program,'scheduled_player_departure'),
        (mods["_m2_rules_additional_beginning"].additional_beginning_runtime_dependencies,program,'additional_beginning'),
        (mods["_m2_rules_additional_end_step"].additional_end_step_runtime_dependencies,program,'additional_end_step'),
        (mods["_m2_triggered_mana_model"].fixed_triggered_mana_runtime_dependencies,program,'fixed_triggered_mana'),
    ):
        try:required.update(resolver(value))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_{label}:invalid:{exc}')
    return required,blockers
