from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import marshal
from operator import attrgetter, is_, itemgetter
import sys
import threading
from ..rules.effect_shape_walkers import decoded_effect_shapes
from .descriptor_requirements import descriptor_requirement_snapshot
from ..rules.activation.restriction_requirements import activation_restriction_runtime_dependencies
from typing import Any, Mapping

"""Descriptor-owned runtime requirements beyond registered operation minima."""

from .cost_runtime_requirements import _cost_metric_runtime_requirements

from ..object_predicate import object_query_capabilities
from ..next_turn_effect import next_turn_effect_dependencies
from ..adventure import ADVENTURE_CAPABILITY,ADVENTURE_COVERAGE
from ..cast_face_offers import OMEN_COVERAGE
from ..omen import OMEN_CAPABILITY
from ..rules.casting_additional_cost_groups import dynamic_additional_cast_cost_dependencies
from ..rules.fixed_homogeneous_target_set_capability_shapes import announced_target_runtime_dependencies
from ..rules.resolution_condition_shapes import bound_resolution_condition_runtime_dependencies
from ..rules.target_hand_count_shapes import target_hand_count_runtime_dependencies
from ..rules.temporary_keyword_removal import temporary_keyword_removal_runtime_dependencies
from ..rules.increment_condition import increment_runtime_dependencies, paid_cast_power_runtime_dependencies
from ..targeted_spell_costs import self_target_reduction_runtime_dependencies
from ..rules.target_characteristic_sets import characteristic_set_runtime_dependencies
from ..multikicker_result_amounts import multikicker_amount_runtime_dependencies
from ..mana_spent_amounts import mana_color_amount_runtime_dependencies
from ..rules.selected_counter_costs import selected_counter_runtime_dependencies
from ..rules.activation.source_counter_choices import any_source_counter_runtime_dependencies
from ..activation_mana_cost import activation_mana_option_runtime_dependencies
from ..rules.source_keyword_choice_shapes import source_keyword_choice_runtime_dependencies
from ..rules.source_protection_choice_shapes import source_protection_choice_runtime_dependencies
from ..rules.source_fixed_protection_shapes import source_fixed_protection_runtime_dependencies
from ..rules.reconfigure import reconfigure_runtime_dependencies
from ..rules.paid_color_entry import paid_color_entry_runtime_dependencies
from ..rules.paid_mana_resolution import paid_mana_resolution_dependencies
from ..rules.provoke_shapes import provoke_program_runtime_dependencies
from ..qualified_hexproof import qualified_hexproof_runtime_dependencies
from ..protection_attachment_exceptions import attached_protection_runtime_dependencies
from ..query_effect_amount_model import cast_x_runtime_dependencies
from ..rules.fixed_resolution_characteristic_shapes import fixed_resolution_characteristics_runtime_dependencies
from ..rules.linked_exile_return_shapes import linked_ability_exile_runtime_dependencies
from ..rules.resolution_characteristic_shapes import fixed_target_color_runtime_dependencies, temporary_creature_type_runtime_dependencies
from ..rules.closed_effect_program_shapes import closed_effect_program_runtime_dependencies
from ..rules.random_graveyard_returns import random_graveyard_return_runtime_dependencies
from ..rules.temporary_cast_restrictions import temporary_cast_runtime_dependencies
from ..rules.keyword_runtime_requirements import keyword_runtime_dependencies
from ..rules.fixed_blocker_restriction_shapes import fixed_blocker_runtime_dependencies
from ..rules.source_block_pairs import source_block_pair_runtime_dependencies
from ..rules.nonmana_buyback_costs import nonmana_buyback_runtime_dependencies
from ..rules.token_prowess_requirements import token_prowess_runtime_dependencies
from ..emblem_program_model import compiled_emblem_runtime_dependencies
from ..rules.city_blessing_shapes import city_activation_runtime_dependencies
from ..rules.graveyard_cast_costs import paid_graveyard_runtime_dependencies


from .descriptor_requirements import typed_result_amount_runtime_dependencies as typed_result_amount_runtime_dependencies
from .typed_amount_requirements import _typed_amount_value_runtime_requirements
from .event_subscription_requirements import _normalized_event_condition_requirements
from .zone_result_runtime_requirements import (
    _zone_move_runtime_requirements, collect_additional_zone_runtime_requirements, stack_spell_target_counter_runtime_dependencies,
    is_closed_target_death_return_program, target_death_return_runtime_dependencies,
)



_MODS_LOADED = False
_m2_semantic_runtime_activated_abilities: Any = None
_m2_rules_attachment_actions: Any = None
_m2_rules_affected_player_sacrifice_capability_shapes: Any = None
_m2_rules_event_player_choice_shapes: Any = None
_m2_rules_target_opponent_counter_choice: Any = None
_m2_rules_source_counter_mill_choice: Any = None
_m2_rules_recipient_counter_damage: Any = None
_m2_rules_paid_discard_damage: Any = None
_m2_rules_private_look_land_or_hand: Any = None
_m2_rules_apnap_type_return: Any = None
_m2_rules_linked_landfall_play: Any = None
_m2_rules_repeat_top_hand_life: Any = None
_m2_rules_magecraft_rummage_ordinal: Any = None
_m2_rules_token_entry_resolution_ordinal: Any = None
_m2_rules_landfall_resolution_ordinal: Any = None
_m2_rules_tap_enchanted_unattach_equipment: Any = None
_m2_rules_self_death_exile_reflexive: Any = None
_m2_rules_entry_pay_life_counters: Any = None
_m2_rules_hit_counter_combat_exile: Any = None
_m2_rules_end_step_total_toughness: Any = None
_m2_rules_sacrifice_reveal_creature_demon: Any = None
_m2_rules_opponent_upkeep_impulse_draw_replacement: Any = None
_m2_rules_end_step_sacrifice_reveal_lesser: Any = None
_m2_rules_industrial_advancement: Any = None
_m2_rules_boonweaver_giant: Any = None
_m2_rules_sycorax_commander: Any = None
_m2_rules_cait_sith_fortune_teller: Any = None
_m2_rules_mysterious_stranger: Any = None
_m2_rules_player_draw_mana_tax: Any = None
_m2_rules_etb_mana_spent_return: Any = None
_m2_rules_noncreature_cast_collection_sacrifice: Any = None
_m2_rules_draw_step_exile_land_or_free_cast: Any = None
_m2_rules_linked_exile_counter_reanimate: Any = None
_m2_rules_keep_three_sacrifice: Any = None
_m2_rules_counter_marked_keep: Any = None
_m2_rules_colored_permanent_sacrifice: Any = None
_m2_rules_ordered_type_sacrifice: Any = None
_m2_rules_sacrifice_discard_fallback: Any = None
_m2_source_maintenance: Any = None
_m2_rules_shared_type_sacrifice: Any = None
_m2_rules_shared_return_shapes: Any = None
_m2_rules_announced_x_player_rounds: Any = None
_m2_rules_paired_token_creators: Any = None
_m2_rules_cycling_activation_x: Any = None
_m2_rules_die_damage_table: Any = None
_m2_rules_optional_source_damage: Any = None
_m2_rules_optional_targeted_control: Any = None
_m2_rules_landfall_life_loss_counters: Any = None
_m2_rules_opponent_damage_source_sacrifice: Any = None
_m2_rules_collective_source_damage: Any = None
_m2_rules_cast_trigger_life_payment: Any = None
_m2_fixed_token_production: Any = None
_m2_rules_token_creation_capability_shapes: Any = None
_m2_token_copy_recipes: Any = None
_m2_rules_protected_attack_payments: Any = None
_m2_rules_opponent_discard_results: Any = None
_m2_rules_selected_discard_draw: Any = None
_m2_rules_watched_combat_draw: Any = None
_m2_rules_entry_and_death_characteristics: Any = None
_m2_rules_announced_token_sweep: Any = None
_m2_rules_controlled_combat_tokens: Any = None
_m2_rules_controlled_combat_monarch: Any = None
_m2_rules_target_graveyard_escape: Any = None
_m2_rules_phase_occurrence_shapes: Any = None
_m2_rules_target_graveyard_flashback: Any = None
_m2_rules_opponents_graveyards_exile_cast: Any = None
_m2_rules_owned_graveyard_turn_play: Any = None
_m2_zone_devour: Any = None
_m2_semantic_runtime_self_entry_counters: Any = None
_m2_rules_color_cast_land_counter: Any = None
_m2_rules_conditional_artifact_results: Any = None
_m2_rules_creature_power_damage_capability_shapes: Any = None
_m2_rules_controller_graveyard_mana_targets: Any = None
_m2_rules_fixed_target_sequence_shapes: Any = None
_m2_rules_announced_x_modal: Any = None
_m2_rules_chosen_attack_turn: Any = None
_m2_rules_linked_graveyard_aura: Any = None
_m2_rules_linked_enchantment_entry: Any = None
_m2_rules_selected_opponent_creature_tokens: Any = None
_m2_rules_library_result_capability_shapes: Any = None
_m2_rules_artifact_sacrifice_return: Any = None
_m2_rules_planar_vote: Any = None
_m2_rules_fame_fortune_choices: Any = None
_m2_rules_announced_destruction_controller_tokens: Any = None
_m2_rules_artifact_destruction_life: Any = None
_m2_rules_artifact_destruction_treasure: Any = None
_m2_rules_nonbasic_land_source_untap: Any = None
_m2_rules_destroyed_creature_copy: Any = None
_m2_rules_linked_death_token_copy: Any = None
_m2_rules_destroyed_creature_toughness_life: Any = None
_m2_rules_stack_controller_life_loss: Any = None
_m2_rules_destroy_nonbasic_land_damage: Any = None
_m2_rules_destroy_other_died_draw: Any = None
_m2_rules_destroy_subtype_toughness_life: Any = None
_m2_rules_target_controller_library_reveal: Any = None
_m2_rules_spell_owner_targets: Any = None
_m2_rules_aura_attachment_targets: Any = None
_m2_rules_compound_target_sets: Any = None
_m2_rules_block_capacity_effect: Any = None
_m2_rules_permanent_predicate_capability_shapes: Any = None
_m2_day_night_model: Any = None
_m2_rules_scheduled_player_shapes: Any = None
_m2_rules_extra_turn_shapes: Any = None
_m2_rules_role_token_shapes: Any = None
_m2_ravenous_model: Any = None
_m2_rules_source_sacrifice_shapes: Any = None
_m2_rules_referenced_damage_shapes: Any = None
_m2_rules_graveyard_self_return: Any = None
_m2_rules_reflexive_payment_shapes: Any = None
_m2_rules_token_creation_reflexive: Any = None
_m2_rules_surveil_reflexive: Any = None
_m2_rules_created_token_counter_shapes: Any = None
_m2_cast_event_amounts: Any = None
_m2_rules_event_spell_copy: Any = None
_m2_rules_gravestorm: Any = None
_m2_rules_demonstrate: Any = None
_m2_rules_ripple: Any = None
_m2_rules_named_card_copy: Any = None
_m2_rules_casting_spell_mana_payments: Any = None
_m2_public_history_query_model: Any = None
_m2_spell_history_ordinal_model: Any = None
_m2_rules_x_cost_spell_history: Any = None
_m2_rules_qualified_attacks: Any = None
_m2_rules_chosen_creature_departure: Any = None
_m2_saddle: Any = None
_m2_rules_entry_permanent_results: Any = None
_m2_rules_transform_capability_shapes: Any = None
_m2_rules_subtype_transform: Any = None
_m2_rules_unblocked_attackers: Any = None
_m2_rules_block_characteristics: Any = None
_m2_rules_attack_batches: Any = None
_m2_rules_combat_damaged_player_metrics: Any = None
_m2_rules_combat_return_search: Any = None
_m2_rules_attacked_player_life: Any = None
_m2_rules_combat_damage_entry_history: Any = None
_m2_rules_event_player_result_shapes: Any = None
_m2_rules_scheduled_turn_skip_shapes: Any = None
_m2_rules_self_zone_move_followups: Any = None
_m2_rules_source_self_entry_counters: Any = None
_m2_rules_combat_defending_players: Any = None
_m2_rules_discard_result_shapes: Any = None
_m2_rules_event_player_targets: Any = None
_m2_rules_per_player_target_sets: Any = None
_m2_rules_reanimation_entry_counters: Any = None
_m2_rules_hand_entry_followup: Any = None
_m2_rules_finality_counters: Any = None
_m2_rules_target_set_result_sequences: Any = None
_m2_rules_targeted_graveyard_outcomes: Any = None
_m2_rules_graveyard_exile_branches: Any = None
_m2_rules_graveyard_exile_tokens: Any = None
_m2_rules_graveyard_exile_type_outcomes: Any = None
_m2_rules_linked_death_exile_life: Any = None
_m2_rules_target_player_sequences: Any = None
_m2_rules_convoked_connive: Any = None
_m2_rules_stack_controller_payment_shapes: Any = None
_m2_rules_fixed_effect_payment_shapes: Any = None
_m2_rules_artifact_search_exchange: Any = None
_m2_rules_modal_node_capabilities: Any = None
_m2_rules_fixed_resolution_mana_shapes: Any = None
_m2_rules_special_node_shapes: Any = None
_m2_rules_discarded_card_cast: Any = None
_m2_rules_state_triggers: Any = None
_m2_rules_received_damage_events: Any = None
_m2_rules_designation_events: Any = None
_m2_rules_room_unlock: Any = None
_m2_source_entry_cast_information: Any = None
_m2_rules_tribute: Any = None
_m2_rules_graveyard_return_choices: Any = None
_m2_rules_targeted_graveyard_exile: Any = None
_m2_rules_additional_beginning: Any = None
_m2_rules_additional_end_step: Any = None
_m2_triggered_mana_model: Any = None
_m2_characteristic_fragments: Any = None
_m2_rules_live_modifier_quantities: Any = None
_m2_rules_combat_player_creature_damage: Any = None
_m2_rules_fixed_dual_damage: Any = None
_m2_rules_enchantment_loyalty_results: Any = None
_m2_rules_announced_three_target_damage: Any = None
_m2_rules_damage_capability_shapes: Any = None
_m2_rules_casting_public_conditions: Any = None
_m2_rules_apnap_counter_attack_truce: Any = None
_m2_rules_event_optional_draw_shapes: Any = None
_m2_rules_fixed_controller_effect_shapes: Any = None
_m2_rules_public_life_gain_scopes: Any = None
_m2_rules_target_library_shuffle: Any = None
_m2_rules_permanent_subtype_hand_queries: Any = None
_m2_source_prevention: Any = None
_m2_rules_target_all_counter_removal: Any = None
_m2_rules_chosen_counter_removal: Any = None
_m2_rules_conditional_target_preparation: Any = None
_m2_reciprocal_power_damage: Any = None
_m2_rules_counter_spell_suspend: Any = None
_m2_rules_counter_spelljack: Any = None
_m2_rules_stack_counter_followup: Any = None
_m2_rules_multikicker_target_shapes: Any = None
_m2_rules_grouped_tapped_merfolk: Any = None
_m2_source_tap_effect: Any = None
_m2_rules_tap_state_capability_shapes: Any = None
_m2_rules_cast_name_graveyard_returns: Any = None
_m2_rules_delayed_draw_capability_shapes: Any = None
_m2_rules_next_creature_cast_entry: Any = None
_m2_rules_same_turn_life_gain_loss: Any = None
_m2_rules_exile_count_reveal: Any = None
_m2_rules_delayed_land_untap: Any = None
_m2_rules_defender_permission_effect: Any = None
_m2_query_effect_amount_model: Any = None
_m2_rules_cast_x_half_life_draw: Any = None
_m2_rules_fixed_effect_clause_shapes: Any = None
_m2_bound_declaration_model: Any = None
_m2_semantic_runtime_conditional_continuous: Any = None
_m2_compiler_attached_ability_templates: Any = None
_m2_compiler_conditional_granted_ability_templates: Any = None
_m2_continuous_conditions: Any = None
_m2_object_predicate: Any = None
_m2_compiler_player_target_protection_nodes: Any = None
_m2_semantic_runtime_continuous_components: Any = None
_m2_semantic_runtime_player_target_protection: Any = None
_m1_event_subscription_requirements: Any = None
_m2_declaration_condition_runtime: Any = None
_m2_rules_attack_counter_unblockable: Any = None
_m2_rules_counter_placement_blocking: Any = None
_m2_rules_echo_capability_shapes: Any = None
_m2_rules_source_counter_reflexive: Any = None
_m2_rules_third_resolved_source_trigger: Any = None
_m2_rules_temporary_all_blockers: Any = None
_m2_rules_temporary_declaration_restrictions: Any = None
_m2_rules_match_outcome_restrictions: Any = None
_m2_semantic_runtime_untap_steps: Any = None
_m2_rules_equipped_planeswalker: Any = None
_m2_rules_equipment_unattach_protection: Any = None
_m2_rules_loyalty_attachment: Any = None
_m2_rules_transform_opponent_win: Any = None
_m2_rules_variable_library_selection_shapes: Any = None
_m2_rules_next_turn_attack_restrictions: Any = None
_m2_rules_temporary_attack_requirements: Any = None
_m2_maximum_hand_size: Any = None
_m2_linked_card_type: Any = None
_m2_rules_linked_entry_opponent: Any = None
_m2_rules_chosen_color_target_shapes: Any = None
_m2_rules_chosen_counter_placement: Any = None
_m2_rules_controlled_attachment_batch: Any = None
_m2_rules_creature_stat_counter_set: Any = None
_m2_rules_time_travel: Any = None
_m2_rules_controlled_arrival_proliferate: Any = None
_m2_rules_captured_draw_keyword_grant: Any = None
_m2_rules_nonhuman_undying_anthem: Any = None
_m1_turn_result_requirements: Any = None
_m2_rules_opponent_blight: Any = None
_m2_rules_excess_damage_treasure: Any = None
_m2_rules_experience_results: Any = None
_m2_rules_optional_counter_capability_shapes: Any = None
_m2_rules_opponent_end_step_zero_life_counter: Any = None
_m2_rules_target_creature_power_results: Any = None
_m2_rules_cumulative_graveyard_upkeep: Any = None
_m2_rules_attachment_source_return: Any = None
_m2_rules_cumulative_effect_cost_upkeep: Any = None
_m2_rules_cumulative_alternative_mana_upkeep: Any = None
_m2_rules_cumulative_counter_upkeep: Any = None
_m2_rules_cumulative_object_upkeep: Any = None
_m2_rules_source_counter_cast_value: Any = None
_m2_rules_event_outcome_shapes: Any = None
_m2_rules_stack_target_change_shapes: Any = None
_m2_rules_stack_spell_copy_shapes: Any = None
_m2_rules_combat_damage_library_access: Any = None
_m2_rules_fixed_counter_movement: Any = None
_m2_rules_departure_counter_transfer: Any = None
_m2_rules_targeted_opponent_library_top: Any = None
_m2_rules_defender_land_reveal: Any = None
_m2_rules_defending_player_top_exile: Any = None
_m2_rules_impulse_access_capability_shapes: Any = None
_m2_rules_land_entry_library_exile: Any = None
_m2_rules_loyalty_spell_results: Any = None
_m2_rules_loyalty_permission_programs: Any = None
_m2_rules_event_damage_sources: Any = None
_m2_rules_library_search_rules: Any = None
_m2_rules_black_devotion_library_search: Any = None
_m2_rules_query_bound_library_search: Any = None
_m2_rules_controlled_land_mana_value_search: Any = None
_m2_rules_current_life_effect_amounts: Any = None
_m2_rules_owned_commander_amount: Any = None
_m2_rules_opponent_draw_result: Any = None
_m2_rules_turn_life_loss_recovery: Any = None
_m2_rules_target_player_query_amounts: Any = None
_m2_rules_per_player_query_life: Any = None
_m2_rules_source_charge_life_totals: Any = None
_m2_semantic_choices_land_surplus: Any = None
_m2_rules_turn_retained_resolution_mana: Any = None
_m2_rules_next_spell_payment: Any = None
_m2_draw_redirect_model: Any = None
_m2_rules_turn_creature_target_prohibition: Any = None
_m2_rules_next_draw_replacement_shapes: Any = None
_m2_kicker: Any = None
_m2_rules_library_order_shapes: Any = None
_m2_rules_controller_hand_exile: Any = None
_m2_rules_player_capped_land_reveal: Any = None
_m2_rules_exert: Any = None
_m2_extra_combat_model: Any = None
_m2_semantic_runtime_action_permissions: Any = None
_m2_semantic_runtime_mana_spending: Any = None
_m2_rules_hideaway_library: Any = None
_m2_rules_hideaway_play: Any = None
_m2_rules_activation_battlefield_grants: Any = None
_m2_end_combat_counterpart_runtime: Any = None
_m1_impending: Any = None
_m2_rules_all_player_turn_rules: Any = None
_m2_rules_main_phase_creature_cohort: Any = None
_m2_rules_turn_match_outcome_protection: Any = None
_m2_semantic_runtime_battlefield_cascade_grants: Any = None
_m2_semantic_runtime_static_cast_rules: Any = None
_m2_rules_characteristic_life_exchange: Any = None
_m2_rules_graveyard_aura_entry: Any = None
_m2_rules_player_life_exchange: Any = None
_m2_rules_random_activation_target: Any = None
_m2_rules_die_roll_draw: Any = None
_m2_rules_die_roll_token_count: Any = None
_m2_rules_rolled_graveyard_reanimation: Any = None
_m2_rules_rolled_combat_counters: Any = None
_m2_rules_targeted_attack_die_copy: Any = None
_m2_rules_die_roll_library_depth: Any = None
_m2_rules_random_opponent_damage: Any = None
_m2_rules_current_combat_blocker_count: Any = None
_m2_rules_defending_land_power_pump: Any = None
_m2_rules_source_power_self_counters: Any = None
_m2_rules_finite_damage_redirection: Any = None
_m2_rules_controller_damage_redirection: Any = None
_m2_rules_grantor_damage_redirection: Any = None
_m2_rules_chosen_damage_redirection: Any = None
_m2_semantic_runtime_random_hand_look: Any = None
_m2_semantic_runtime_announced_unblockable_power: Any = None
_m2_semantic_runtime_damage_and_controller_draw_x: Any = None
_m2_semantic_runtime_turn_graveyard_loss: Any = None
_m2_semantic_runtime_goad_draw_mana: Any = None
_m2_semantic_runtime_roll_d4_treasure_pass_right: Any = None
_m2_semantic_runtime_target_become_prepared: Any = None
_m2_semantic_runtime_multi_zone_artifact_copy: Any = None
_m2_semantic_runtime_ghost_vacuum: Any = None
_m2_semantic_runtime_mass_sacrifice_reanimate_prior: Any = None
_m2_semantic_runtime_graveyard_adventure: Any = None
_m2_rules_qualified_destruction: Any = None
_m2_rules_temporary_ability_grant: Any = None
_m2_rules_untap_tap_damage_grant: Any = None
_m2_rules_departing_x_reflexive: Any = None
_m2_rules_name_stickers: Any = None
_m2_resolving_cast_budget_model: Any = None
_m2_rules_source_counter_kind_draw: Any = None
_m2_rules_source_mutation_damage: Any = None
_m2_rules_paid_entrant_artifact_copy: Any = None
_m2_semantic_runtime_target_requirements: Any = None
_m2_rules_prevention_component_shapes: Any = None
_m2_rules_linked_loyalty_emblem: Any = None
_m2_rules_commander_entry_counter_riders: Any = None
_m2_rules_target_land_type: Any = None
_m2_rules_graveyard_recycling: Any = None
_m2_preparation: Any = None
_m2_rules_fuse_shapes: Any = None
_m2_rules_variable_private_draw: Any = None
_m2_rules_cast_hand_refill: Any = None
_m2_rules_matching_discard_counter: Any = None
_m2_rules_controller_end_step_hand_refill: Any = None
_m2_rules_controller_step_hand_refill: Any = None
_m2_rules_resolved_land_name: Any = None
_m2_rules_colored_hand_reveals: Any = None
_m1_independent_seat_runtime_requirements: Any = None
_m2_rules_occurrence_object_results: Any = None
_m2_rules_announced_artifact_copy: Any = None
_m2_semantic_runtime_emerge: Any = None
_m2_rules_temporary_target_interaction_shapes: Any = None
_m2_rules_opponent_caster_discard_payment: Any = None


def _load_lazy_modules() -> None:
    global _MODS_LOADED
    if _MODS_LOADED:
        return
    global _m2_semantic_runtime_activated_abilities
    global _m2_rules_attachment_actions
    global _m2_rules_affected_player_sacrifice_capability_shapes
    global _m2_rules_event_player_choice_shapes
    global _m2_rules_target_opponent_counter_choice
    global _m2_rules_source_counter_mill_choice
    global _m2_rules_recipient_counter_damage
    global _m2_rules_paid_discard_damage
    global _m2_rules_private_look_land_or_hand
    global _m2_rules_apnap_type_return
    global _m2_rules_linked_landfall_play
    global _m2_rules_repeat_top_hand_life
    global _m2_rules_magecraft_rummage_ordinal
    global _m2_rules_token_entry_resolution_ordinal
    global _m2_rules_landfall_resolution_ordinal
    global _m2_rules_tap_enchanted_unattach_equipment
    global _m2_rules_self_death_exile_reflexive
    global _m2_rules_entry_pay_life_counters
    global _m2_rules_hit_counter_combat_exile
    global _m2_rules_end_step_total_toughness
    global _m2_rules_sacrifice_reveal_creature_demon
    global _m2_rules_opponent_upkeep_impulse_draw_replacement
    global _m2_rules_end_step_sacrifice_reveal_lesser
    global _m2_rules_industrial_advancement
    global _m2_rules_boonweaver_giant
    global _m2_rules_sycorax_commander
    global _m2_rules_cait_sith_fortune_teller
    global _m2_rules_mysterious_stranger
    global _m2_rules_player_draw_mana_tax
    global _m2_rules_etb_mana_spent_return
    global _m2_rules_noncreature_cast_collection_sacrifice
    global _m2_rules_draw_step_exile_land_or_free_cast
    global _m2_rules_linked_exile_counter_reanimate
    global _m2_rules_keep_three_sacrifice
    global _m2_rules_counter_marked_keep
    global _m2_rules_colored_permanent_sacrifice
    global _m2_rules_ordered_type_sacrifice
    global _m2_rules_sacrifice_discard_fallback
    global _m2_source_maintenance
    global _m2_rules_shared_type_sacrifice
    global _m2_rules_shared_return_shapes
    global _m2_rules_announced_x_player_rounds
    global _m2_rules_paired_token_creators
    global _m2_rules_cycling_activation_x
    global _m2_rules_die_damage_table
    global _m2_rules_optional_source_damage
    global _m2_rules_optional_targeted_control
    global _m2_rules_landfall_life_loss_counters
    global _m2_rules_opponent_damage_source_sacrifice
    global _m2_rules_collective_source_damage
    global _m2_rules_cast_trigger_life_payment
    global _m2_fixed_token_production
    global _m2_rules_token_creation_capability_shapes
    global _m2_token_copy_recipes
    global _m2_rules_protected_attack_payments
    global _m2_rules_opponent_discard_results
    global _m2_rules_selected_discard_draw
    global _m2_rules_watched_combat_draw
    global _m2_rules_entry_and_death_characteristics
    global _m2_rules_announced_token_sweep
    global _m2_rules_controlled_combat_tokens
    global _m2_rules_controlled_combat_monarch
    global _m2_rules_target_graveyard_escape
    global _m2_rules_phase_occurrence_shapes
    global _m2_rules_target_graveyard_flashback
    global _m2_rules_opponents_graveyards_exile_cast
    global _m2_rules_owned_graveyard_turn_play
    global _m2_zone_devour
    global _m2_semantic_runtime_self_entry_counters
    global _m2_rules_color_cast_land_counter
    global _m2_rules_conditional_artifact_results
    global _m2_rules_creature_power_damage_capability_shapes
    global _m2_rules_controller_graveyard_mana_targets
    global _m2_rules_fixed_target_sequence_shapes
    global _m2_rules_announced_x_modal
    global _m2_rules_chosen_attack_turn
    global _m2_rules_linked_graveyard_aura
    global _m2_rules_linked_enchantment_entry
    global _m2_rules_selected_opponent_creature_tokens
    global _m2_rules_library_result_capability_shapes
    global _m2_rules_artifact_sacrifice_return
    global _m2_rules_planar_vote
    global _m2_rules_fame_fortune_choices
    global _m2_rules_announced_destruction_controller_tokens
    global _m2_rules_artifact_destruction_life
    global _m2_rules_artifact_destruction_treasure
    global _m2_rules_nonbasic_land_source_untap
    global _m2_rules_destroyed_creature_copy
    global _m2_rules_linked_death_token_copy
    global _m2_rules_destroyed_creature_toughness_life
    global _m2_rules_stack_controller_life_loss
    global _m2_rules_destroy_nonbasic_land_damage
    global _m2_rules_destroy_other_died_draw
    global _m2_rules_destroy_subtype_toughness_life
    global _m2_rules_target_controller_library_reveal
    global _m2_rules_spell_owner_targets
    global _m2_rules_aura_attachment_targets
    global _m2_rules_compound_target_sets
    global _m2_rules_block_capacity_effect
    global _m2_rules_permanent_predicate_capability_shapes
    global _m2_day_night_model
    global _m2_rules_scheduled_player_shapes
    global _m2_rules_extra_turn_shapes
    global _m2_rules_role_token_shapes
    global _m2_ravenous_model
    global _m2_rules_source_sacrifice_shapes
    global _m2_rules_referenced_damage_shapes
    global _m2_rules_graveyard_self_return
    global _m2_rules_reflexive_payment_shapes
    global _m2_rules_token_creation_reflexive
    global _m2_rules_surveil_reflexive
    global _m2_rules_created_token_counter_shapes
    global _m2_cast_event_amounts
    global _m2_rules_event_spell_copy
    global _m2_rules_gravestorm
    global _m2_rules_demonstrate
    global _m2_rules_ripple
    global _m2_rules_named_card_copy
    global _m2_rules_casting_spell_mana_payments
    global _m2_public_history_query_model
    global _m2_spell_history_ordinal_model
    global _m2_rules_x_cost_spell_history
    global _m2_rules_qualified_attacks
    global _m2_rules_chosen_creature_departure
    global _m2_saddle
    global _m2_rules_entry_permanent_results
    global _m2_rules_transform_capability_shapes
    global _m2_rules_subtype_transform
    global _m2_rules_unblocked_attackers
    global _m2_rules_block_characteristics
    global _m2_rules_attack_batches
    global _m2_rules_combat_damaged_player_metrics
    global _m2_rules_combat_return_search
    global _m2_rules_attacked_player_life
    global _m2_rules_combat_damage_entry_history
    global _m2_rules_event_player_result_shapes
    global _m2_rules_scheduled_turn_skip_shapes
    global _m2_rules_self_zone_move_followups
    global _m2_rules_source_self_entry_counters
    global _m2_rules_combat_defending_players
    global _m2_rules_discard_result_shapes
    global _m2_rules_event_player_targets
    global _m2_rules_per_player_target_sets
    global _m2_rules_reanimation_entry_counters
    global _m2_rules_hand_entry_followup
    global _m2_rules_finality_counters
    global _m2_rules_target_set_result_sequences
    global _m2_rules_targeted_graveyard_outcomes
    global _m2_rules_graveyard_exile_branches
    global _m2_rules_graveyard_exile_tokens
    global _m2_rules_graveyard_exile_type_outcomes
    global _m2_rules_linked_death_exile_life
    global _m2_rules_target_player_sequences
    global _m2_rules_convoked_connive
    global _m2_rules_stack_controller_payment_shapes
    global _m2_rules_fixed_effect_payment_shapes
    global _m2_rules_artifact_search_exchange
    global _m2_rules_modal_node_capabilities
    global _m2_rules_fixed_resolution_mana_shapes
    global _m2_rules_special_node_shapes
    global _m2_rules_discarded_card_cast
    global _m2_rules_state_triggers
    global _m2_rules_received_damage_events
    global _m2_rules_designation_events
    global _m2_rules_room_unlock
    global _m2_source_entry_cast_information
    global _m2_rules_tribute
    global _m2_rules_graveyard_return_choices
    global _m2_rules_targeted_graveyard_exile
    global _m2_rules_additional_beginning
    global _m2_rules_additional_end_step
    global _m2_triggered_mana_model
    global _m2_characteristic_fragments
    global _m2_rules_live_modifier_quantities
    global _m2_rules_combat_player_creature_damage
    global _m2_rules_fixed_dual_damage
    global _m2_rules_enchantment_loyalty_results
    global _m2_rules_announced_three_target_damage
    global _m2_rules_damage_capability_shapes
    global _m2_rules_casting_public_conditions
    global _m2_rules_apnap_counter_attack_truce
    global _m2_rules_event_optional_draw_shapes
    global _m2_rules_fixed_controller_effect_shapes
    global _m2_rules_public_life_gain_scopes
    global _m2_rules_target_library_shuffle
    global _m2_rules_permanent_subtype_hand_queries
    global _m2_source_prevention
    global _m2_rules_target_all_counter_removal
    global _m2_rules_chosen_counter_removal
    global _m2_rules_conditional_target_preparation
    global _m2_reciprocal_power_damage
    global _m2_rules_counter_spell_suspend
    global _m2_rules_counter_spelljack
    global _m2_rules_stack_counter_followup
    global _m2_rules_multikicker_target_shapes
    global _m2_rules_grouped_tapped_merfolk
    global _m2_source_tap_effect
    global _m2_rules_tap_state_capability_shapes
    global _m2_rules_cast_name_graveyard_returns
    global _m2_rules_delayed_draw_capability_shapes
    global _m2_rules_next_creature_cast_entry
    global _m2_rules_same_turn_life_gain_loss
    global _m2_rules_exile_count_reveal
    global _m2_rules_delayed_land_untap
    global _m2_rules_defender_permission_effect
    global _m2_query_effect_amount_model
    global _m2_rules_cast_x_half_life_draw
    global _m2_rules_fixed_effect_clause_shapes
    global _m2_bound_declaration_model
    global _m2_semantic_runtime_conditional_continuous
    global _m2_compiler_attached_ability_templates
    global _m2_compiler_conditional_granted_ability_templates
    global _m2_continuous_conditions
    global _m2_object_predicate
    global _m2_compiler_player_target_protection_nodes
    global _m2_semantic_runtime_continuous_components
    global _m2_semantic_runtime_player_target_protection
    global _m1_event_subscription_requirements
    global _m2_declaration_condition_runtime
    global _m2_rules_attack_counter_unblockable
    global _m2_rules_counter_placement_blocking
    global _m2_rules_echo_capability_shapes
    global _m2_rules_source_counter_reflexive
    global _m2_rules_third_resolved_source_trigger
    global _m2_rules_temporary_all_blockers
    global _m2_rules_temporary_declaration_restrictions
    global _m2_rules_match_outcome_restrictions
    global _m2_semantic_runtime_untap_steps
    global _m2_rules_equipped_planeswalker
    global _m2_rules_equipment_unattach_protection
    global _m2_rules_loyalty_attachment
    global _m2_rules_transform_opponent_win
    global _m2_rules_variable_library_selection_shapes
    global _m2_rules_next_turn_attack_restrictions
    global _m2_rules_temporary_attack_requirements
    global _m2_maximum_hand_size
    global _m2_linked_card_type
    global _m2_rules_linked_entry_opponent
    global _m2_rules_chosen_color_target_shapes
    global _m2_rules_chosen_counter_placement
    global _m2_rules_controlled_attachment_batch
    global _m2_rules_creature_stat_counter_set
    global _m2_rules_time_travel
    global _m2_rules_controlled_arrival_proliferate
    global _m2_rules_captured_draw_keyword_grant
    global _m2_rules_nonhuman_undying_anthem
    global _m1_turn_result_requirements
    global _m2_rules_opponent_blight
    global _m2_rules_excess_damage_treasure
    global _m2_rules_experience_results
    global _m2_rules_optional_counter_capability_shapes
    global _m2_rules_opponent_end_step_zero_life_counter
    global _m2_rules_target_creature_power_results
    global _m2_rules_cumulative_graveyard_upkeep
    global _m2_rules_attachment_source_return
    global _m2_rules_cumulative_effect_cost_upkeep
    global _m2_rules_cumulative_alternative_mana_upkeep
    global _m2_rules_cumulative_counter_upkeep
    global _m2_rules_cumulative_object_upkeep
    global _m2_rules_source_counter_cast_value
    global _m2_rules_event_outcome_shapes
    global _m2_rules_stack_target_change_shapes
    global _m2_rules_stack_spell_copy_shapes
    global _m2_rules_combat_damage_library_access
    global _m2_rules_fixed_counter_movement
    global _m2_rules_departure_counter_transfer
    global _m2_rules_targeted_opponent_library_top
    global _m2_rules_defender_land_reveal
    global _m2_rules_defending_player_top_exile
    global _m2_rules_impulse_access_capability_shapes
    global _m2_rules_land_entry_library_exile
    global _m2_rules_loyalty_spell_results
    global _m2_rules_loyalty_permission_programs
    global _m2_rules_event_damage_sources
    global _m2_rules_library_search_rules
    global _m2_rules_black_devotion_library_search
    global _m2_rules_query_bound_library_search
    global _m2_rules_controlled_land_mana_value_search
    global _m2_rules_current_life_effect_amounts
    global _m2_rules_owned_commander_amount
    global _m2_rules_opponent_draw_result
    global _m2_rules_turn_life_loss_recovery
    global _m2_rules_target_player_query_amounts
    global _m2_rules_per_player_query_life
    global _m2_rules_source_charge_life_totals
    global _m2_semantic_choices_land_surplus
    global _m2_rules_turn_retained_resolution_mana
    global _m2_rules_next_spell_payment
    global _m2_draw_redirect_model
    global _m2_rules_turn_creature_target_prohibition
    global _m2_rules_next_draw_replacement_shapes
    global _m2_kicker
    global _m2_rules_library_order_shapes
    global _m2_rules_controller_hand_exile
    global _m2_rules_player_capped_land_reveal
    global _m2_rules_exert
    global _m2_extra_combat_model
    global _m2_semantic_runtime_action_permissions
    global _m2_semantic_runtime_mana_spending
    global _m2_rules_hideaway_library
    global _m2_rules_hideaway_play
    global _m2_rules_activation_battlefield_grants
    global _m2_end_combat_counterpart_runtime
    global _m1_impending
    global _m2_rules_all_player_turn_rules
    global _m2_rules_main_phase_creature_cohort
    global _m2_rules_turn_match_outcome_protection
    global _m2_semantic_runtime_battlefield_cascade_grants
    global _m2_semantic_runtime_static_cast_rules
    global _m2_rules_characteristic_life_exchange
    global _m2_rules_graveyard_aura_entry
    global _m2_rules_player_life_exchange
    global _m2_rules_random_activation_target
    global _m2_rules_die_roll_draw
    global _m2_rules_die_roll_token_count
    global _m2_rules_rolled_graveyard_reanimation
    global _m2_rules_rolled_combat_counters
    global _m2_rules_targeted_attack_die_copy
    global _m2_rules_die_roll_library_depth
    global _m2_rules_random_opponent_damage
    global _m2_rules_current_combat_blocker_count
    global _m2_rules_defending_land_power_pump
    global _m2_rules_source_power_self_counters
    global _m2_rules_finite_damage_redirection
    global _m2_rules_controller_damage_redirection
    global _m2_rules_grantor_damage_redirection
    global _m2_rules_chosen_damage_redirection
    global _m2_semantic_runtime_random_hand_look
    global _m2_semantic_runtime_announced_unblockable_power
    global _m2_semantic_runtime_damage_and_controller_draw_x
    global _m2_semantic_runtime_turn_graveyard_loss
    global _m2_semantic_runtime_goad_draw_mana
    global _m2_semantic_runtime_roll_d4_treasure_pass_right
    global _m2_semantic_runtime_target_become_prepared
    global _m2_semantic_runtime_multi_zone_artifact_copy
    global _m2_semantic_runtime_ghost_vacuum
    global _m2_semantic_runtime_mass_sacrifice_reanimate_prior
    global _m2_semantic_runtime_graveyard_adventure
    global _m2_rules_qualified_destruction
    global _m2_rules_temporary_ability_grant
    global _m2_rules_untap_tap_damage_grant
    global _m2_rules_departing_x_reflexive
    global _m2_rules_name_stickers
    global _m2_resolving_cast_budget_model
    global _m2_rules_source_counter_kind_draw
    global _m2_rules_source_mutation_damage
    global _m2_rules_paid_entrant_artifact_copy
    global _m2_semantic_runtime_target_requirements
    global _m2_rules_prevention_component_shapes
    global _m2_rules_linked_loyalty_emblem
    global _m2_rules_commander_entry_counter_riders
    global _m2_rules_target_land_type
    global _m2_rules_graveyard_recycling
    global _m2_preparation
    global _m2_rules_fuse_shapes
    global _m2_rules_variable_private_draw
    global _m2_rules_cast_hand_refill
    global _m2_rules_matching_discard_counter
    global _m2_rules_controller_end_step_hand_refill
    global _m2_rules_controller_step_hand_refill
    global _m2_rules_resolved_land_name
    global _m2_rules_colored_hand_reveals
    global _m1_independent_seat_runtime_requirements
    global _m2_rules_occurrence_object_results
    global _m2_rules_announced_artifact_copy
    global _m2_semantic_runtime_emerge
    global _m2_rules_temporary_target_interaction_shapes
    global _m2_rules_opponent_caster_discard_payment
    from ..semantic_runtime import activated_abilities as _m2_semantic_runtime_activated_abilities
    from ..rules import attachment_actions as _m2_rules_attachment_actions
    from ..rules import affected_player_sacrifice_capability_shapes as _m2_rules_affected_player_sacrifice_capability_shapes
    from ..rules import event_player_choice_shapes as _m2_rules_event_player_choice_shapes
    from ..rules import target_opponent_counter_choice as _m2_rules_target_opponent_counter_choice
    from ..rules import source_counter_mill_choice as _m2_rules_source_counter_mill_choice
    from ..rules import recipient_counter_damage as _m2_rules_recipient_counter_damage
    from ..rules import paid_discard_damage as _m2_rules_paid_discard_damage
    from ..rules import private_look_land_or_hand as _m2_rules_private_look_land_or_hand
    from ..rules import apnap_type_return as _m2_rules_apnap_type_return
    from ..rules import linked_landfall_play as _m2_rules_linked_landfall_play
    from ..rules import repeat_top_hand_life as _m2_rules_repeat_top_hand_life
    from ..rules import magecraft_rummage_ordinal as _m2_rules_magecraft_rummage_ordinal
    from ..rules import token_entry_resolution_ordinal as _m2_rules_token_entry_resolution_ordinal
    from ..rules import landfall_resolution_ordinal as _m2_rules_landfall_resolution_ordinal
    from ..rules import tap_enchanted_unattach_equipment as _m2_rules_tap_enchanted_unattach_equipment
    from ..rules import self_death_exile_reflexive as _m2_rules_self_death_exile_reflexive
    from ..rules import entry_pay_life_counters as _m2_rules_entry_pay_life_counters
    from ..rules import hit_counter_combat_exile as _m2_rules_hit_counter_combat_exile
    from ..rules import end_step_total_toughness as _m2_rules_end_step_total_toughness
    from ..rules import sacrifice_reveal_creature_demon as _m2_rules_sacrifice_reveal_creature_demon
    from ..rules import opponent_upkeep_impulse_draw_replacement as _m2_rules_opponent_upkeep_impulse_draw_replacement
    from ..rules import end_step_sacrifice_reveal_lesser as _m2_rules_end_step_sacrifice_reveal_lesser
    from ..rules import industrial_advancement as _m2_rules_industrial_advancement
    from ..rules import boonweaver_giant as _m2_rules_boonweaver_giant
    from ..rules import sycorax_commander as _m2_rules_sycorax_commander
    from ..rules import cait_sith_fortune_teller as _m2_rules_cait_sith_fortune_teller
    from ..rules import mysterious_stranger as _m2_rules_mysterious_stranger
    from ..rules import player_draw_mana_tax as _m2_rules_player_draw_mana_tax
    from ..rules import etb_mana_spent_return as _m2_rules_etb_mana_spent_return
    from ..rules import noncreature_cast_collection_sacrifice as _m2_rules_noncreature_cast_collection_sacrifice
    from ..rules import draw_step_exile_land_or_free_cast as _m2_rules_draw_step_exile_land_or_free_cast
    from ..rules import linked_exile_counter_reanimate as _m2_rules_linked_exile_counter_reanimate
    from ..rules import keep_three_sacrifice as _m2_rules_keep_three_sacrifice
    from ..rules import counter_marked_keep as _m2_rules_counter_marked_keep
    from ..rules import colored_permanent_sacrifice as _m2_rules_colored_permanent_sacrifice
    from ..rules import ordered_type_sacrifice as _m2_rules_ordered_type_sacrifice
    from ..rules import sacrifice_discard_fallback as _m2_rules_sacrifice_discard_fallback
    from .. import source_maintenance as _m2_source_maintenance
    from ..rules import shared_type_sacrifice as _m2_rules_shared_type_sacrifice
    from ..rules import shared_return_shapes as _m2_rules_shared_return_shapes
    from ..rules import announced_x_player_rounds as _m2_rules_announced_x_player_rounds
    from ..rules import paired_token_creators as _m2_rules_paired_token_creators
    from ..rules import cycling_activation_x as _m2_rules_cycling_activation_x
    from ..rules import die_damage_table as _m2_rules_die_damage_table
    from ..rules import optional_source_damage as _m2_rules_optional_source_damage
    from ..rules import optional_targeted_control as _m2_rules_optional_targeted_control
    from ..rules import landfall_life_loss_counters as _m2_rules_landfall_life_loss_counters
    from ..rules import opponent_damage_source_sacrifice as _m2_rules_opponent_damage_source_sacrifice
    from ..rules import collective_source_damage as _m2_rules_collective_source_damage
    from ..rules import cast_trigger_life_payment as _m2_rules_cast_trigger_life_payment
    from .. import fixed_token_production as _m2_fixed_token_production
    from ..rules import token_creation_capability_shapes as _m2_rules_token_creation_capability_shapes
    from .. import token_copy_recipes as _m2_token_copy_recipes
    from ..rules import protected_attack_payments as _m2_rules_protected_attack_payments
    from ..rules import opponent_discard_results as _m2_rules_opponent_discard_results
    from ..rules import selected_discard_draw as _m2_rules_selected_discard_draw
    from ..rules import watched_combat_draw as _m2_rules_watched_combat_draw
    from ..rules import entry_and_death_characteristics as _m2_rules_entry_and_death_characteristics
    from ..rules import announced_token_sweep as _m2_rules_announced_token_sweep
    from ..rules import controlled_combat_tokens as _m2_rules_controlled_combat_tokens
    from ..rules import controlled_combat_monarch as _m2_rules_controlled_combat_monarch
    from ..rules import target_graveyard_escape as _m2_rules_target_graveyard_escape
    from ..rules import phase_occurrence_shapes as _m2_rules_phase_occurrence_shapes
    from ..rules import target_graveyard_flashback as _m2_rules_target_graveyard_flashback
    from ..rules import opponents_graveyards_exile_cast as _m2_rules_opponents_graveyards_exile_cast
    from ..rules import owned_graveyard_turn_play as _m2_rules_owned_graveyard_turn_play
    from .. import zone_devour as _m2_zone_devour
    from ..semantic_runtime import self_entry_counters as _m2_semantic_runtime_self_entry_counters
    from ..rules import color_cast_land_counter as _m2_rules_color_cast_land_counter
    from ..rules import conditional_artifact_results as _m2_rules_conditional_artifact_results
    from ..rules import creature_power_damage_capability_shapes as _m2_rules_creature_power_damage_capability_shapes
    from ..rules import controller_graveyard_mana_targets as _m2_rules_controller_graveyard_mana_targets
    from ..rules import fixed_target_sequence_shapes as _m2_rules_fixed_target_sequence_shapes
    from ..rules import announced_x_modal as _m2_rules_announced_x_modal
    from ..rules import chosen_attack_turn as _m2_rules_chosen_attack_turn
    from ..rules import linked_graveyard_aura as _m2_rules_linked_graveyard_aura
    from ..rules import linked_enchantment_entry as _m2_rules_linked_enchantment_entry
    from ..rules import selected_opponent_creature_tokens as _m2_rules_selected_opponent_creature_tokens
    from ..rules import library_result_capability_shapes as _m2_rules_library_result_capability_shapes
    from ..rules import artifact_sacrifice_return as _m2_rules_artifact_sacrifice_return
    from ..rules import planar_vote as _m2_rules_planar_vote
    from ..rules import fame_fortune_choices as _m2_rules_fame_fortune_choices
    from ..rules import announced_destruction_controller_tokens as _m2_rules_announced_destruction_controller_tokens
    from ..rules import artifact_destruction_life as _m2_rules_artifact_destruction_life
    from ..rules import artifact_destruction_treasure as _m2_rules_artifact_destruction_treasure
    from ..rules import nonbasic_land_source_untap as _m2_rules_nonbasic_land_source_untap
    from ..rules import destroyed_creature_copy as _m2_rules_destroyed_creature_copy
    from ..rules import linked_death_token_copy as _m2_rules_linked_death_token_copy
    from ..rules import destroyed_creature_toughness_life as _m2_rules_destroyed_creature_toughness_life
    from ..rules import stack_controller_life_loss as _m2_rules_stack_controller_life_loss
    from ..rules import destroy_nonbasic_land_damage as _m2_rules_destroy_nonbasic_land_damage
    from ..rules import destroy_other_died_draw as _m2_rules_destroy_other_died_draw
    from ..rules import destroy_subtype_toughness_life as _m2_rules_destroy_subtype_toughness_life
    from ..rules import target_controller_library_reveal as _m2_rules_target_controller_library_reveal
    from ..rules import spell_owner_targets as _m2_rules_spell_owner_targets
    from ..rules import aura_attachment_targets as _m2_rules_aura_attachment_targets
    from ..rules import compound_target_sets as _m2_rules_compound_target_sets
    from ..rules import block_capacity_effect as _m2_rules_block_capacity_effect
    from ..rules import permanent_predicate_capability_shapes as _m2_rules_permanent_predicate_capability_shapes
    from .. import day_night_model as _m2_day_night_model
    from ..rules import scheduled_player_shapes as _m2_rules_scheduled_player_shapes
    from ..rules import extra_turn_shapes as _m2_rules_extra_turn_shapes
    from ..rules import role_token_shapes as _m2_rules_role_token_shapes
    from .. import ravenous_model as _m2_ravenous_model
    from ..rules import source_sacrifice_shapes as _m2_rules_source_sacrifice_shapes
    from ..rules import referenced_damage_shapes as _m2_rules_referenced_damage_shapes
    from ..rules import graveyard_self_return as _m2_rules_graveyard_self_return
    from ..rules import reflexive_payment_shapes as _m2_rules_reflexive_payment_shapes
    from ..rules import token_creation_reflexive as _m2_rules_token_creation_reflexive
    from ..rules import surveil_reflexive as _m2_rules_surveil_reflexive
    from ..rules import created_token_counter_shapes as _m2_rules_created_token_counter_shapes
    from .. import cast_event_amounts as _m2_cast_event_amounts
    from ..rules import event_spell_copy as _m2_rules_event_spell_copy
    from ..rules import gravestorm as _m2_rules_gravestorm
    from ..rules import demonstrate as _m2_rules_demonstrate
    from ..rules import ripple as _m2_rules_ripple
    from ..rules import named_card_copy as _m2_rules_named_card_copy
    from ..rules.casting import spell_mana_payments as _m2_rules_casting_spell_mana_payments
    from .. import public_history_query_model as _m2_public_history_query_model
    from .. import spell_history_ordinal_model as _m2_spell_history_ordinal_model
    from ..rules import x_cost_spell_history as _m2_rules_x_cost_spell_history
    from ..rules import qualified_attacks as _m2_rules_qualified_attacks
    from ..rules import chosen_creature_departure as _m2_rules_chosen_creature_departure
    from .. import saddle as _m2_saddle
    from ..rules import entry_permanent_results as _m2_rules_entry_permanent_results
    from ..rules import transform_capability_shapes as _m2_rules_transform_capability_shapes
    from ..rules import subtype_transform as _m2_rules_subtype_transform
    from ..rules import unblocked_attackers as _m2_rules_unblocked_attackers
    from ..rules import block_characteristics as _m2_rules_block_characteristics
    from ..rules import attack_batches as _m2_rules_attack_batches
    from ..rules import combat_damaged_player_metrics as _m2_rules_combat_damaged_player_metrics
    from ..rules import combat_return_search as _m2_rules_combat_return_search
    from ..rules import attacked_player_life as _m2_rules_attacked_player_life
    from ..rules import combat_damage_entry_history as _m2_rules_combat_damage_entry_history
    from ..rules import event_player_result_shapes as _m2_rules_event_player_result_shapes
    from ..rules import scheduled_turn_skip_shapes as _m2_rules_scheduled_turn_skip_shapes
    from ..rules import self_zone_move_followups as _m2_rules_self_zone_move_followups
    from ..rules import source_self_entry_counters as _m2_rules_source_self_entry_counters
    from ..rules import combat_defending_players as _m2_rules_combat_defending_players
    from ..rules import discard_result_shapes as _m2_rules_discard_result_shapes
    from ..rules import event_player_targets as _m2_rules_event_player_targets
    from ..rules import per_player_target_sets as _m2_rules_per_player_target_sets
    from ..rules import reanimation_entry_counters as _m2_rules_reanimation_entry_counters
    from ..rules import hand_entry_followup as _m2_rules_hand_entry_followup
    from ..rules import finality_counters as _m2_rules_finality_counters
    from ..rules import target_set_result_sequences as _m2_rules_target_set_result_sequences
    from ..rules import targeted_graveyard_outcomes as _m2_rules_targeted_graveyard_outcomes
    from ..rules import graveyard_exile_branches as _m2_rules_graveyard_exile_branches
    from ..rules import graveyard_exile_tokens as _m2_rules_graveyard_exile_tokens
    from ..rules import graveyard_exile_type_outcomes as _m2_rules_graveyard_exile_type_outcomes
    from ..rules import linked_death_exile_life as _m2_rules_linked_death_exile_life
    from ..rules import target_player_sequences as _m2_rules_target_player_sequences
    from ..rules import convoked_connive as _m2_rules_convoked_connive
    from ..rules import stack_controller_payment_shapes as _m2_rules_stack_controller_payment_shapes
    from ..rules import fixed_effect_payment_shapes as _m2_rules_fixed_effect_payment_shapes
    from ..rules import artifact_search_exchange as _m2_rules_artifact_search_exchange
    from ..rules import modal_node_capabilities as _m2_rules_modal_node_capabilities
    from ..rules import fixed_resolution_mana_shapes as _m2_rules_fixed_resolution_mana_shapes
    from ..rules import special_node_shapes as _m2_rules_special_node_shapes
    from ..rules import discarded_card_cast as _m2_rules_discarded_card_cast
    from ..rules import state_triggers as _m2_rules_state_triggers
    from ..rules import received_damage_events as _m2_rules_received_damage_events
    from ..rules import designation_events as _m2_rules_designation_events
    from ..rules import room_unlock as _m2_rules_room_unlock
    from .. import source_entry_cast_information as _m2_source_entry_cast_information
    from ..rules import tribute as _m2_rules_tribute
    from ..rules import graveyard_return_choices as _m2_rules_graveyard_return_choices
    from ..rules import targeted_graveyard_exile as _m2_rules_targeted_graveyard_exile
    from ..rules import additional_beginning as _m2_rules_additional_beginning
    from ..rules import additional_end_step as _m2_rules_additional_end_step
    from .. import triggered_mana_model as _m2_triggered_mana_model
    from .. import characteristic_fragments as _m2_characteristic_fragments
    from ..rules import live_modifier_quantities as _m2_rules_live_modifier_quantities
    from ..rules import combat_player_creature_damage as _m2_rules_combat_player_creature_damage
    from ..rules import fixed_dual_damage as _m2_rules_fixed_dual_damage
    from ..rules import enchantment_loyalty_results as _m2_rules_enchantment_loyalty_results
    from ..rules import announced_three_target_damage as _m2_rules_announced_three_target_damage
    from ..rules import damage_capability_shapes as _m2_rules_damage_capability_shapes
    from ..rules.casting import public_conditions as _m2_rules_casting_public_conditions
    from ..rules import apnap_counter_attack_truce as _m2_rules_apnap_counter_attack_truce
    from ..rules import event_optional_draw_shapes as _m2_rules_event_optional_draw_shapes
    from ..rules import fixed_controller_effect_shapes as _m2_rules_fixed_controller_effect_shapes
    from ..rules import public_life_gain_scopes as _m2_rules_public_life_gain_scopes
    from ..rules import target_library_shuffle as _m2_rules_target_library_shuffle
    from ..rules import permanent_subtype_hand_queries as _m2_rules_permanent_subtype_hand_queries
    from .. import source_prevention as _m2_source_prevention
    from ..rules import target_all_counter_removal as _m2_rules_target_all_counter_removal
    from ..rules import chosen_counter_removal as _m2_rules_chosen_counter_removal
    from ..rules import conditional_target_preparation as _m2_rules_conditional_target_preparation
    from .. import reciprocal_power_damage as _m2_reciprocal_power_damage
    from ..rules import counter_spell_suspend as _m2_rules_counter_spell_suspend
    from ..rules import counter_spelljack as _m2_rules_counter_spelljack
    from ..rules import stack_counter_followup as _m2_rules_stack_counter_followup
    from ..rules import multikicker_target_shapes as _m2_rules_multikicker_target_shapes
    from ..rules import grouped_tapped_merfolk as _m2_rules_grouped_tapped_merfolk
    from .. import source_tap_effect as _m2_source_tap_effect
    from ..rules import tap_state_capability_shapes as _m2_rules_tap_state_capability_shapes
    from ..rules import cast_name_graveyard_returns as _m2_rules_cast_name_graveyard_returns
    from ..rules import delayed_draw_capability_shapes as _m2_rules_delayed_draw_capability_shapes
    from ..rules import next_creature_cast_entry as _m2_rules_next_creature_cast_entry
    from ..rules import same_turn_life_gain_loss as _m2_rules_same_turn_life_gain_loss
    from ..rules import exile_count_reveal as _m2_rules_exile_count_reveal
    from ..rules import delayed_land_untap as _m2_rules_delayed_land_untap
    from ..rules import defender_permission_effect as _m2_rules_defender_permission_effect
    from .. import query_effect_amount_model as _m2_query_effect_amount_model
    from ..rules import cast_x_half_life_draw as _m2_rules_cast_x_half_life_draw
    from ..rules import fixed_effect_clause_shapes as _m2_rules_fixed_effect_clause_shapes
    from .. import bound_declaration_model as _m2_bound_declaration_model
    from ..semantic_runtime import conditional_continuous as _m2_semantic_runtime_conditional_continuous
    from ..compiler import attached_ability_templates as _m2_compiler_attached_ability_templates
    from ..compiler import conditional_granted_ability_templates as _m2_compiler_conditional_granted_ability_templates
    from .. import continuous_conditions as _m2_continuous_conditions
    from .. import object_predicate as _m2_object_predicate
    from ..compiler import player_target_protection_nodes as _m2_compiler_player_target_protection_nodes
    from ..semantic_runtime import continuous_components as _m2_semantic_runtime_continuous_components
    from ..semantic_runtime import player_target_protection as _m2_semantic_runtime_player_target_protection
    from . import event_subscription_requirements as _m1_event_subscription_requirements
    from .. import declaration_condition_runtime as _m2_declaration_condition_runtime
    from ..rules import attack_counter_unblockable as _m2_rules_attack_counter_unblockable
    from ..rules import counter_placement_blocking as _m2_rules_counter_placement_blocking
    from ..rules import echo_capability_shapes as _m2_rules_echo_capability_shapes
    from ..rules import source_counter_reflexive as _m2_rules_source_counter_reflexive
    from ..rules import third_resolved_source_trigger as _m2_rules_third_resolved_source_trigger
    from ..rules import temporary_all_blockers as _m2_rules_temporary_all_blockers
    from ..rules import temporary_declaration_restrictions as _m2_rules_temporary_declaration_restrictions
    from ..rules import match_outcome_restrictions as _m2_rules_match_outcome_restrictions
    from ..semantic_runtime import untap_steps as _m2_semantic_runtime_untap_steps
    from ..rules import equipped_planeswalker as _m2_rules_equipped_planeswalker
    from ..rules import equipment_unattach_protection as _m2_rules_equipment_unattach_protection
    from ..rules import loyalty_attachment as _m2_rules_loyalty_attachment
    from ..rules import transform_opponent_win as _m2_rules_transform_opponent_win
    from ..rules import variable_library_selection_shapes as _m2_rules_variable_library_selection_shapes
    from ..rules import next_turn_attack_restrictions as _m2_rules_next_turn_attack_restrictions
    from ..rules import temporary_attack_requirements as _m2_rules_temporary_attack_requirements
    from .. import maximum_hand_size as _m2_maximum_hand_size
    from .. import linked_card_type as _m2_linked_card_type
    from ..rules import linked_entry_opponent as _m2_rules_linked_entry_opponent
    from ..rules import chosen_color_target_shapes as _m2_rules_chosen_color_target_shapes
    from ..rules import chosen_counter_placement as _m2_rules_chosen_counter_placement
    from ..rules import controlled_attachment_batch as _m2_rules_controlled_attachment_batch
    from ..rules import creature_stat_counter_set as _m2_rules_creature_stat_counter_set
    from ..rules import time_travel as _m2_rules_time_travel
    from ..rules import controlled_arrival_proliferate as _m2_rules_controlled_arrival_proliferate
    from ..rules import captured_draw_keyword_grant as _m2_rules_captured_draw_keyword_grant
    from ..rules import nonhuman_undying_anthem as _m2_rules_nonhuman_undying_anthem
    from . import turn_result_requirements as _m1_turn_result_requirements
    from ..rules import opponent_blight as _m2_rules_opponent_blight
    from ..rules import excess_damage_treasure as _m2_rules_excess_damage_treasure
    from ..rules import experience_results as _m2_rules_experience_results
    from ..rules import optional_counter_capability_shapes as _m2_rules_optional_counter_capability_shapes
    from ..rules import opponent_end_step_zero_life_counter as _m2_rules_opponent_end_step_zero_life_counter
    from ..rules import target_creature_power_results as _m2_rules_target_creature_power_results
    from ..rules import cumulative_graveyard_upkeep as _m2_rules_cumulative_graveyard_upkeep
    from ..rules import attachment_source_return as _m2_rules_attachment_source_return
    from ..rules import cumulative_effect_cost_upkeep as _m2_rules_cumulative_effect_cost_upkeep
    from ..rules import cumulative_alternative_mana_upkeep as _m2_rules_cumulative_alternative_mana_upkeep
    from ..rules import cumulative_counter_upkeep as _m2_rules_cumulative_counter_upkeep
    from ..rules import cumulative_object_upkeep as _m2_rules_cumulative_object_upkeep
    from ..rules import source_counter_cast_value as _m2_rules_source_counter_cast_value
    from ..rules import event_outcome_shapes as _m2_rules_event_outcome_shapes
    from ..rules import stack_target_change_shapes as _m2_rules_stack_target_change_shapes
    from ..rules import stack_spell_copy_shapes as _m2_rules_stack_spell_copy_shapes
    from ..rules import combat_damage_library_access as _m2_rules_combat_damage_library_access
    from ..rules import fixed_counter_movement as _m2_rules_fixed_counter_movement
    from ..rules import departure_counter_transfer as _m2_rules_departure_counter_transfer
    from ..rules import targeted_opponent_library_top as _m2_rules_targeted_opponent_library_top
    from ..rules import defender_land_reveal as _m2_rules_defender_land_reveal
    from ..rules import defending_player_top_exile as _m2_rules_defending_player_top_exile
    from ..rules import impulse_access_capability_shapes as _m2_rules_impulse_access_capability_shapes
    from ..rules import land_entry_library_exile as _m2_rules_land_entry_library_exile
    from ..rules import loyalty_spell_results as _m2_rules_loyalty_spell_results
    from ..rules import loyalty_permission_programs as _m2_rules_loyalty_permission_programs
    from ..rules import event_damage_sources as _m2_rules_event_damage_sources
    from ..rules import library_search_rules as _m2_rules_library_search_rules
    from ..rules import black_devotion_library_search as _m2_rules_black_devotion_library_search
    from ..rules import query_bound_library_search as _m2_rules_query_bound_library_search
    from ..rules import controlled_land_mana_value_search as _m2_rules_controlled_land_mana_value_search
    from ..rules import current_life_effect_amounts as _m2_rules_current_life_effect_amounts
    from ..rules import owned_commander_amount as _m2_rules_owned_commander_amount
    from ..rules import opponent_draw_result as _m2_rules_opponent_draw_result
    from ..rules import turn_life_loss_recovery as _m2_rules_turn_life_loss_recovery
    from ..rules import target_player_query_amounts as _m2_rules_target_player_query_amounts
    from ..rules import per_player_query_life as _m2_rules_per_player_query_life
    from ..rules import source_charge_life_totals as _m2_rules_source_charge_life_totals
    from ..semantic_choices import land_surplus as _m2_semantic_choices_land_surplus
    from ..rules import turn_retained_resolution_mana as _m2_rules_turn_retained_resolution_mana
    from ..rules import next_spell_payment as _m2_rules_next_spell_payment
    from .. import draw_redirect_model as _m2_draw_redirect_model
    from ..rules import turn_creature_target_prohibition as _m2_rules_turn_creature_target_prohibition
    from ..rules import next_draw_replacement_shapes as _m2_rules_next_draw_replacement_shapes
    from .. import kicker as _m2_kicker
    from ..rules import library_order_shapes as _m2_rules_library_order_shapes
    from ..rules import controller_hand_exile as _m2_rules_controller_hand_exile
    from ..rules import player_capped_land_reveal as _m2_rules_player_capped_land_reveal
    from ..rules import exert as _m2_rules_exert
    from .. import extra_combat_model as _m2_extra_combat_model
    from ..semantic_runtime import action_permissions as _m2_semantic_runtime_action_permissions
    from ..semantic_runtime import mana_spending as _m2_semantic_runtime_mana_spending
    from ..rules import hideaway_library as _m2_rules_hideaway_library
    from ..rules import hideaway_play as _m2_rules_hideaway_play
    from ..rules.activation import battlefield_grants as _m2_rules_activation_battlefield_grants
    from .. import end_combat_counterpart_runtime as _m2_end_combat_counterpart_runtime
    from . import impending as _m1_impending
    from ..rules import all_player_turn_rules as _m2_rules_all_player_turn_rules
    from ..rules import main_phase_creature_cohort as _m2_rules_main_phase_creature_cohort
    from ..rules import turn_match_outcome_protection as _m2_rules_turn_match_outcome_protection
    from ..semantic_runtime import battlefield_cascade_grants as _m2_semantic_runtime_battlefield_cascade_grants
    from ..semantic_runtime import static_cast_rules as _m2_semantic_runtime_static_cast_rules
    from ..rules import characteristic_life_exchange as _m2_rules_characteristic_life_exchange
    from ..rules import graveyard_aura_entry as _m2_rules_graveyard_aura_entry
    from ..rules import player_life_exchange as _m2_rules_player_life_exchange
    from ..rules import random_activation_target as _m2_rules_random_activation_target
    from ..rules import die_roll_draw as _m2_rules_die_roll_draw
    from ..rules import die_roll_token_count as _m2_rules_die_roll_token_count
    from ..rules import rolled_graveyard_reanimation as _m2_rules_rolled_graveyard_reanimation
    from ..rules import rolled_combat_counters as _m2_rules_rolled_combat_counters
    from ..rules import targeted_attack_die_copy as _m2_rules_targeted_attack_die_copy
    from ..rules import die_roll_library_depth as _m2_rules_die_roll_library_depth
    from ..rules import random_opponent_damage as _m2_rules_random_opponent_damage
    from ..rules import current_combat_blocker_count as _m2_rules_current_combat_blocker_count
    from ..rules import defending_land_power_pump as _m2_rules_defending_land_power_pump
    from ..rules import source_power_self_counters as _m2_rules_source_power_self_counters
    from ..rules import finite_damage_redirection as _m2_rules_finite_damage_redirection
    from ..rules import controller_damage_redirection as _m2_rules_controller_damage_redirection
    from ..rules import grantor_damage_redirection as _m2_rules_grantor_damage_redirection
    from ..rules import chosen_damage_redirection as _m2_rules_chosen_damage_redirection
    from ..semantic_runtime import random_hand_look as _m2_semantic_runtime_random_hand_look
    from ..semantic_runtime import announced_unblockable_power as _m2_semantic_runtime_announced_unblockable_power
    from ..semantic_runtime import damage_and_controller_draw_x as _m2_semantic_runtime_damage_and_controller_draw_x
    from ..semantic_runtime import turn_graveyard_loss as _m2_semantic_runtime_turn_graveyard_loss
    from ..semantic_runtime import goad_draw_mana as _m2_semantic_runtime_goad_draw_mana
    from ..semantic_runtime import roll_d4_treasure_pass_right as _m2_semantic_runtime_roll_d4_treasure_pass_right
    from ..semantic_runtime import target_become_prepared as _m2_semantic_runtime_target_become_prepared
    from ..semantic_runtime import multi_zone_artifact_copy as _m2_semantic_runtime_multi_zone_artifact_copy
    from ..semantic_runtime import ghost_vacuum as _m2_semantic_runtime_ghost_vacuum
    from ..semantic_runtime import mass_sacrifice_reanimate_prior as _m2_semantic_runtime_mass_sacrifice_reanimate_prior
    from ..semantic_runtime import graveyard_adventure as _m2_semantic_runtime_graveyard_adventure
    from ..rules import qualified_destruction as _m2_rules_qualified_destruction
    from ..rules import temporary_ability_grant as _m2_rules_temporary_ability_grant
    from ..rules import untap_tap_damage_grant as _m2_rules_untap_tap_damage_grant
    from ..rules import departing_x_reflexive as _m2_rules_departing_x_reflexive
    from ..rules import name_stickers as _m2_rules_name_stickers
    from .. import resolving_cast_budget_model as _m2_resolving_cast_budget_model
    from ..rules import source_counter_kind_draw as _m2_rules_source_counter_kind_draw
    from ..rules import source_mutation_damage as _m2_rules_source_mutation_damage
    from ..rules import paid_entrant_artifact_copy as _m2_rules_paid_entrant_artifact_copy
    from ..semantic_runtime import target_requirements as _m2_semantic_runtime_target_requirements
    from ..rules import prevention_component_shapes as _m2_rules_prevention_component_shapes
    from ..rules import linked_loyalty_emblem as _m2_rules_linked_loyalty_emblem
    from ..rules import commander_entry_counter_riders as _m2_rules_commander_entry_counter_riders
    from ..rules import target_land_type as _m2_rules_target_land_type
    from ..rules import graveyard_recycling as _m2_rules_graveyard_recycling
    from .. import preparation as _m2_preparation
    from ..rules import fuse_shapes as _m2_rules_fuse_shapes
    from ..rules import variable_private_draw as _m2_rules_variable_private_draw
    from ..rules import cast_hand_refill as _m2_rules_cast_hand_refill
    from ..rules import matching_discard_counter as _m2_rules_matching_discard_counter
    from ..rules import controller_end_step_hand_refill as _m2_rules_controller_end_step_hand_refill
    from ..rules import controller_step_hand_refill as _m2_rules_controller_step_hand_refill
    from ..rules import resolved_land_name as _m2_rules_resolved_land_name
    from ..rules import colored_hand_reveals as _m2_rules_colored_hand_reveals
    from . import independent_seat_runtime_requirements as _m1_independent_seat_runtime_requirements
    from ..rules import occurrence_object_results as _m2_rules_occurrence_object_results
    from ..rules import announced_artifact_copy as _m2_rules_announced_artifact_copy
    from ..semantic_runtime import emerge as _m2_semantic_runtime_emerge
    from ..rules import temporary_target_interaction_shapes as _m2_rules_temporary_target_interaction_shapes
    from ..rules import opponent_caster_discard_payment as _m2_rules_opponent_caster_discard_payment
    _MODS_LOADED = True

def nonmana_equip_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    if program.event != 'activate' or _m2_semantic_runtime_activated_abilities.is_structural_activated_ability_catalog_program(program):return ()
    required = set()
    for ability in _m2_semantic_runtime_activated_abilities.activated_abilities_from_descriptors(program.handlers):
        if ability.builtin_semantic_key != 'builtin:equip':continue
        required.update(('attachment.action.fixed_source', 'target.revalidate_resolution'))
        if (
            ability.life_payment or ability.energy_payment or ability.choices
            or ability.source_counter_removal_cost is not None
        ):
            required.add(_m2_rules_attachment_actions.FIXED_NONMANA_EQUIP_CAPABILITY)
        else:
            restricted = (ability.activation_limit is not None or ability.target_schema is not None
                and set(ability.target_schema) - {'zones', 'categories', 'controller', 'creature', 'count'})
            required.add(_m2_rules_attachment_actions.FIXED_RESTRICTED_EQUIP_CAPABILITY if restricted else 'attachment.equip.fixed_mana')
    return tuple(sorted(required))


def _affected_player_choice_runtime_requirements(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    required, blockers = set(), set()
    for resolver, label in (
        (_m2_rules_color_cast_land_counter.runtime_dependencies, "color_cast_land_counter"),
        (_m2_rules_affected_player_sacrifice_capability_shapes.source_excluded_sacrifice_runtime_dependencies, "source_exclusion"),
        (_m2_rules_affected_player_sacrifice_capability_shapes.other_player_sacrifice_runtime_dependencies, "other_player_sacrifice"),
        (_m2_rules_affected_player_sacrifice_capability_shapes.most_lands_attack_sacrifice_runtime_dependencies, "most_lands_attack_sacrifice"),
        (_m2_rules_affected_player_sacrifice_capability_shapes.greatest_power_sacrifice_runtime_dependencies, "greatest_power_sacrifice"),
        (_m2_rules_event_player_choice_shapes.spell_caster_land_return_runtime_dependencies, "spell_caster_land_return"),
        (_m2_rules_event_player_choice_shapes.upkeep_creature_return_runtime_dependencies, "upkeep_creature_return"),
        (_m2_rules_target_opponent_counter_choice.target_opponent_counter_choice_runtime_dependencies, "target_opponent_counter_choice"),
        (_m2_rules_source_counter_mill_choice.source_counter_mill_program_dependencies, "source_counter_mill"),
        (_m2_rules_recipient_counter_damage.recipient_counter_damage_program_dependencies, "recipient_counter_damage"),
        (_m2_rules_paid_discard_damage.paid_nonland_damage_program_dependencies, "paid_nonland_discard_damage"),
        (_m2_rules_private_look_land_or_hand.private_land_hand_program_dependencies, "private_land_hand"),
        (_m2_rules_apnap_type_return.type_return_program_dependencies, "apnap_type_return"),
        (_m2_rules_linked_landfall_play.exploration_program_dependencies, "linked_landfall_play"),
        (_m2_rules_repeat_top_hand_life.repeat_top_hand_life_program_dependencies, "repeat_top_hand_life"),
        (_m2_rules_magecraft_rummage_ordinal.magecraft_ordinal_program_dependencies, "magecraft_rummage_ordinal"),
        (_m2_rules_token_entry_resolution_ordinal.program_dependencies, "token_entry_resolution_ordinal"),
        (_m2_rules_landfall_resolution_ordinal.program_dependencies, "landfall_resolution_ordinal"),
        (_m2_rules_tap_enchanted_unattach_equipment.program_dependencies, "tap_enchanted_unattach_equipment"),
        (_m2_rules_self_death_exile_reflexive.program_dependencies, "self_death_exile_reflexive"),
        (_m2_rules_entry_pay_life_counters.program_dependencies, "entry_pay_life_counters"),
        (_m2_rules_hit_counter_combat_exile.program_dependencies, "hit_counter_combat_exile"),
        (_m2_rules_end_step_total_toughness.program_dependencies, "end_step_total_toughness"),
        (_m2_rules_sacrifice_reveal_creature_demon.program_dependencies, "sacrifice_reveal_creature_demon"),
        (_m2_rules_opponent_upkeep_impulse_draw_replacement.program_dependencies, "opponent_upkeep_impulse_draw_replacement"),
        (_m2_rules_end_step_sacrifice_reveal_lesser.program_dependencies, "end_step_sacrifice_reveal_lesser"),
        (_m2_rules_industrial_advancement.program_dependencies, "industrial_advancement"),
        (_m2_rules_boonweaver_giant.program_dependencies, "boonweaver_giant"),
        (_m2_rules_sycorax_commander.program_dependencies, "sycorax_commander"),
        (_m2_rules_cait_sith_fortune_teller.program_dependencies, "cait_sith_fortune_teller"),
        (_m2_rules_mysterious_stranger.program_dependencies, "mysterious_stranger"),
        (_m2_rules_player_draw_mana_tax.program_dependencies, "player_draw_mana_tax"),
        (_m2_rules_etb_mana_spent_return.program_dependencies, "etb_mana_spent_return"),
        (_m2_rules_noncreature_cast_collection_sacrifice.program_dependencies, "noncreature_cast_collection_sacrifice"),
        (_m2_rules_draw_step_exile_land_or_free_cast.program_dependencies, "draw_step_exile_land_or_free_cast"),
        (_m2_rules_linked_exile_counter_reanimate.program_dependencies, "linked_exile_counter_reanimate"),
        (_m2_rules_keep_three_sacrifice.keep_three_sacrifice_runtime_dependencies, "keep_three_sacrifice"),
        (_m2_rules_counter_marked_keep.keep_counter_runtime_dependencies, "counter_marked_keep"),
        (_m2_rules_ordered_type_sacrifice.ordered_type_sacrifice_program_dependencies, "ordered_type_sacrifice"),
        (_m2_rules_colored_permanent_sacrifice.all_colored_sacrifice_program_dependencies, "all_colored_sacrifice"),
        (_m2_rules_sacrifice_discard_fallback.sacrifice_discard_fallback_program_dependencies, "sacrifice_discard_fallback"),
        (_m2_source_maintenance.mandatory_creature_source_fallback_program_dependencies, "mandatory_creature_source_fallback"),
        (_m2_rules_shared_type_sacrifice.shared_type_sacrifice_runtime_dependencies, "shared_type_sacrifice"),
        (_m2_rules_shared_return_shapes.shared_return_program_dependencies, "shared_type_return"),
        (_m2_rules_announced_x_player_rounds.announced_x_player_rounds_program_dependencies, "announced_x_player_rounds"),
        (_m2_rules_paired_token_creators.paired_token_program_dependencies, "paired_token_creators"),
        (_m2_rules_cycling_activation_x.cycling_x_token_program_dependencies, "cycling_x_token"),
        (_m2_rules_die_damage_table.die_damage_table_runtime_dependencies, "creature_damage_table"),
        (_m2_rules_optional_source_damage.optional_source_damage_runtime_dependencies, "optional_source_damage"),
        (_m2_rules_optional_targeted_control.optional_targeted_control_runtime_dependencies, "optional_targeted_control"),
        (_m2_rules_landfall_life_loss_counters.optional_loss_source_counter_runtime_dependencies, "optional_loss_source_counters"),
        (_m2_rules_opponent_damage_source_sacrifice.opponent_damage_source_sacrifice_runtime_dependencies, "opponent_damage_source_sacrifice"),
        (_m2_rules_collective_source_damage.collective_source_damage_runtime_dependencies, "collective_source_damage"),
        (_m2_rules_cast_trigger_life_payment.cast_trigger_life_payment_runtime_dependencies, "cast_trigger_life_payment"),
        (_m2_fixed_token_production.announced_populate_runtime_dependencies, "announced_populate"),
        (_m2_rules_token_creation_capability_shapes.source_bound_populate_runtime_dependencies, "source_bound_populate"),
        (_m2_rules_token_creation_capability_shapes.chosen_entry_token_copy_program_dependencies, "chosen_entry_token_copy"),
        (_m2_token_copy_recipes.optional_controlled_token_copy_runtime_dependencies, "optional_controlled_token_copy"),
        (_m2_rules_protected_attack_payments.protected_attack_payment_runtime_dependencies, "protected_attack_payment"),
        (_m2_rules_opponent_discard_results.opponent_discard_runtime_dependencies, "opponent_effect_discard"),
        (_m2_rules_selected_discard_draw.selected_discard_draw_program_dependencies, "selected_discard_draw"),
        (_m2_rules_watched_combat_draw.watched_combat_draw_program_dependencies, "watched_combat_draw"),
        (_m2_rules_entry_and_death_characteristics.death_enchantment_return_runtime_dependencies, "death_enchantment_return"),
        (_m2_rules_entry_and_death_characteristics.creature_entry_pump_runtime_dependencies, "creature_entry_pump"),
        (_m2_rules_announced_token_sweep.token_sweep_program_dependencies, "cast_x_token_sweep"),
        (_m2_rules_controlled_combat_tokens.controlled_combat_token_program_dependencies, "controlled_combat_token"),
        (_m2_rules_controlled_combat_monarch.controlled_combat_monarch_program_dependencies, "controlled_combat_monarch"),
        (_m2_rules_target_graveyard_escape.target_graveyard_escape_runtime_dependencies, "target_graveyard_escape"),
        (_m2_rules_phase_occurrence_shapes.phase_in_token_runtime_dependencies, "phase_in_token"),
        (_m2_rules_target_graveyard_flashback.target_graveyard_flashback_runtime_dependencies, "target_graveyard_flashback"),
        (_m2_rules_target_graveyard_flashback.graveyard_flashback_set_runtime_dependencies, "graveyard_flashback_set"),
        (_m2_rules_opponents_graveyards_exile_cast.exile_pool_runtime_dependencies, "opponents_graveyard_exile_cast"),
        (_m2_rules_owned_graveyard_turn_play.graveyard_turn_play_runtime_dependencies, "owned_graveyard_turn_play"),
        (_m2_zone_devour.devour_entry_result_runtime_dependencies, "devour_entry_result"),
        (_m2_semantic_runtime_self_entry_counters.entry_counter_transfer_runtime_dependencies, "entry_counter_transfer"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")
    return required, blockers


def _target_shape_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    try:
        required.update(_m2_rules_conditional_artifact_results.conditional_target_branch_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_emblem_artifact_animation:invalid:{exc}")

    try:
        required.update(_m2_rules_chosen_attack_turn.chosen_attack_turn_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_attack_turn:invalid:{exc}")

    try:
        required.update(_m2_rules_selected_opponent_creature_tokens.opponent_creature_token_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_selected_opponent_creature_tokens:invalid:{exc}")
    try:
        required.update(_m2_rules_announced_x_modal.announced_x_modal_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_announced_x_modal:invalid:{exc}")
    for resolve, label in (
        (_m2_rules_fixed_target_sequence_shapes.extended_fixed_target_sequence_runtime_dependencies, "extended_fixed_target_sequence"),
        (_m2_rules_controller_graveyard_mana_targets.controller_graveyard_mana_program_dependencies, "controller_graveyard_mana_target"),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")

    try:
        required.update(_m2_rules_creature_power_damage_capability_shapes.target_power_damage_cohort_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_power_damage:invalid:{exc}")

    for resolve, label in ((_m2_rules_linked_graveyard_aura.linked_graveyard_aura_program_dependencies, "linked_graveyard_aura"),
                           (_m2_rules_creature_power_damage_capability_shapes.trample_bite_program_dependencies, "trample_bite")):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


    try:
        required.update(_m2_rules_library_result_capability_shapes.public_search_split_runtime_dependencies(program))
        required.update(_m2_rules_linked_enchantment_entry.linked_enchantment_entry_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_public_search_split:invalid:{exc}")

    try:
        required.update(_m2_rules_artifact_sacrifice_return.artifact_sacrifice_return_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_artifact_sacrifice_return:invalid:{exc}")
    try:
        required.update(_m2_rules_planar_vote.runtime(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_planar_vote:invalid:{exc}")

    try:
        required.update(_m2_rules_fame_fortune_choices.fame_fortune_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_fame_fortune:invalid:{exc}")

    try:
        required.update(_m2_rules_artifact_destruction_life.artifact_destruction_life_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_artifact_destruction_life:invalid:{exc}")

    try:
        required.update(_m2_rules_stack_controller_life_loss.program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_stack_controller_life_loss:invalid:{exc}")

    try:
        required.update(_m2_rules_destroyed_creature_toughness_life.optional_destroyed_creature_toughness_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroyed_creature_toughness:invalid:{exc}")
    try:
        required.update(_m2_rules_destroy_nonbasic_land_damage.destroy_nonbasic_land_damage_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_nonbasic_land_damage:invalid:{exc}")
    try:
        required.update(_m2_rules_destroy_other_died_draw.destroy_other_died_draw_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_other_died_draw:invalid:{exc}")
    try:
        required.update(_m2_rules_destroy_subtype_toughness_life.destroy_subtype_toughness_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroy_subtype_toughness:invalid:{exc}")

    try:
        required.update(_m2_rules_linked_death_token_copy.linked_death_token_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_linked_death_token_copy:invalid:{exc}")
    try:
        required.update(_m2_rules_linked_death_token_copy.source_death_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_source_death_copy:invalid:{exc}")
    try:
        required.update(_m2_rules_destroyed_creature_copy.destroyed_creature_copy_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_destroyed_creature_copy:invalid:{exc}")
    try:
        required.update(_m2_rules_nonbasic_land_source_untap.nonbasic_land_source_untap_program_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_nonbasic_target_source_untap:invalid:{exc}")
    try:
        required.update(_m2_rules_announced_destruction_controller_tokens.announced_destruction_controller_token_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_announced_destruction_controller_tokens:invalid:{exc}")
    try:
        required.update(_m2_rules_artifact_destruction_treasure.artifact_destruction_treasure_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_artifact_destruction_treasure:invalid:{exc}")

    try:
        required.update(_m2_rules_target_controller_library_reveal.target_controller_library_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_target_controller_library_reveal:invalid:{exc}")
    try:
        required.update(_m2_rules_block_capacity_effect.required_block_capacity_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_required_block_capacity:invalid:{exc}')
    try:required.update(_m2_rules_compound_target_sets.optional_destroy_roles_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_optional_destroy_roles:invalid:{exc}')

    _m2_rules_permanent_predicate_capability_shapes.collect_fixed_permanent_target_runtime_requirements(program, required, blockers)
    try:required.update(_m2_rules_spell_owner_targets.spell_owner_target_dependencies(getattr(program,'target_schema',None)))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_spell_owner_target:invalid:{exc}')
    try:required.update(_m2_rules_aura_attachment_targets.aura_attachment_destruction_dependencies(program.effects, program.target_schema))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_aura_attachment_target:invalid:{exc}')


def _scheduled_and_day_night_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    return (*_m2_rules_scheduled_player_shapes.scheduled_player_departure_runtime_dependencies(program),
            *_m2_day_night_model.day_night_toggle_runtime_dependencies(program))


def _source_event_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    try:
        required.update(_m2_rules_extra_turn_shapes.compensated_turn_control_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_compensated_turn_control:invalid:{exc}")
    try:required.update(_m2_rules_token_creation_capability_shapes.entry_x_program_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_entry_x_amount:invalid:{exc}')
    try:
        required.update(_m2_rules_role_token_shapes.shared_royal_target_runtime_dependencies(program))
        required.update(_m2_rules_role_token_shapes.shared_monster_target_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f'runtime_shared_role_target:invalid:{exc}')
    try:required.update(_m2_ravenous_model.ravenous_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_ravenous:invalid:{exc}')
    try:required.update(_m2_rules_source_sacrifice_shapes.fixed_source_sacrifice_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_source_sacrifice:invalid:{exc}')
    try:required.update(_m2_rules_referenced_damage_shapes.referenced_damage_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_referenced_damage:invalid:{exc}')
    try:required.update(_m2_rules_graveyard_self_return.graveyard_self_return_runtime_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_graveyard_source_return:invalid:{exc}')


def _reflexive_and_cast_event_queries(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    return (
        (_m2_rules_reflexive_payment_shapes.reflexive_payment_runtime_dependencies,program,'reflexive_payment'),
        (_m2_rules_token_creation_reflexive.token_creation_reflexive_runtime_dependencies,program,'token_creation_reflexive'),
        (_m2_rules_surveil_reflexive.runtime_dependencies,program,'surveil_return_reflexive'),
        (_m2_rules_token_creation_reflexive.empower_jace_runtime_dependencies,program,'empower_jace'),
        (_m2_rules_created_token_counter_shapes.announced_x_token_wipe_runtime_dependencies,program,'announced_x_created_token_destruction'),
        (_m2_rules_created_token_counter_shapes.granted_attachment_counter_runtime_dependencies,program,'granted_attack_attachment_counters'),
        (_m2_cast_event_amounts.cast_mana_value_runtime_dependencies,program,'cast_spell_mana_value'),
        (_m2_rules_event_spell_copy.cast_copy_runtime_dependencies,program,'event_spell_copy'),
        (_m2_rules_gravestorm.gravestorm_program_dependencies,program,'gravestorm'),
        (_m2_rules_demonstrate.demonstrate_program_dependencies,program,'demonstrate'),
        (_m2_rules_ripple.ripple_program_dependencies,program,'ripple'),
        (_m2_rules_named_card_copy.program_dependencies,program,'distinct_named_copy'),
        (_m2_rules_casting_spell_mana_payments.expend_runtime_dependencies,program,'expend'),
    )


def _event_query_runtime_requirements(program):
    """Infer descriptor-owned subscriptions and normalized event queries."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    required, blockers = _affected_player_choice_runtime_requirements(program)
    _source_event_runtime_requirements(program, required, blockers)
    _target_shape_runtime_requirements(program, required, blockers)
    _normalized_event_condition_requirements(program, required, blockers)
    for resolver,value,label in (
        (_m2_rules_chosen_creature_departure.linked_creature_runtime_dependencies,program,'linked_creature_departure'),
        (_m2_public_history_query_model.public_history_query_dependencies,program.event_condition,'public_history'),
        (_m2_spell_history_ordinal_model.qualified_spell_ordinal_dependencies,program.event_condition,'qualified_spell_ordinal'),
        (_m2_rules_x_cost_spell_history.first_x_cost_trigger_dependencies,program.event_condition,'first_x_cost_spell_cast'),
        (_m2_rules_qualified_attacks.qualified_attack_runtime_dependencies,program,'qualified_attack'),
        (_m2_saddle.saddle_activation_runtime_dependencies,program,'saddle_activation'),
        (_m2_rules_entry_permanent_results.entry_animation_runtime_dependencies,program,'entry_animation'),
        (_m2_rules_entry_permanent_results.entry_destroy_runtime_dependencies,program,'entry_destroy'),
        (_m2_rules_entry_permanent_results.tapped_entry_untap_runtime_dependencies, program, 'tapped_entry_untap'),
        (_m2_rules_entry_permanent_results.untapped_entry_tap_runtime_dependencies, program, 'untapped_opponent_entry_tap'),
        (_m2_rules_transform_capability_shapes.triggered_source_transform_runtime_dependencies,program,'triggered_source_transform'),
        (_m2_rules_subtype_transform.subtype_transform_runtime_dependencies,program,'fixed_subtype_transform'),
        (_m2_saddle.saddled_attack_runtime_dependencies,program,'saddled_attack'),
        (_m2_rules_unblocked_attackers.unblocked_attacker_runtime_dependencies,program,'unblocked_attacker'),
        (_m2_rules_block_characteristics.qualified_block_runtime_dependencies,program,'qualified_block'),
        (_m2_rules_attack_batches.qualified_attack_batch_runtime_dependencies,program,'qualified_attack_batch'),
        (_m2_rules_attacked_player_life.attacked_player_life_runtime_dependencies,program,'attacked_player_life'),
        (_m2_rules_combat_damage_entry_history.combat_damage_entry_runtime_dependencies,program,'combat_damage_entry_history'),
        (_m2_rules_event_player_result_shapes.event_player_damage_runtime_dependencies,program,'event_player_damage'),
        (_m2_rules_event_player_result_shapes.spell_cast_count_life_runtime_dependencies,program,'spell_cast_count_life'),
        (_m2_rules_scheduled_turn_skip_shapes.scheduled_turn_skip_event_dependencies,program,'scheduled_turn_skip_player'),
        (_m2_rules_self_zone_move_followups.self_entry_followup_runtime_dependencies,program,'self_entry_followup'),
        (_m2_rules_source_self_entry_counters.source_self_entry_counter_runtime_dependencies,program,'source_self_entry_counter'),
        (_m2_rules_combat_defending_players.combat_defending_player_runtime_dependencies,program,'combat_defending_player'),
        (_m2_rules_discard_result_shapes.event_player_discard_result_runtime_dependencies,program,'event_player_discard_result'),
        (_m2_rules_event_player_result_shapes.damaged_player_artifact_treasure_runtime_dependencies,program,'damaged_player_artifact_treasures'),
        (_m2_rules_combat_damaged_player_metrics.program_dependencies, program, 'combat_damaged_player_metric_comparisons'),
        (_m2_rules_combat_return_search.program_dependencies, program, 'combat_return_search'),
        (_m2_rules_event_player_targets.event_player_target_runtime_dependencies,program,'event_player_target'),
        (_m2_rules_per_player_target_sets.per_player_target_runtime_dependencies,program,'per_player_targets'),
        (_m2_rules_reanimation_entry_counters.reanimation_entry_counter_runtime_dependencies,program,'reanimation_entry_counters'),
        (_m2_rules_hand_entry_followup.hand_entry_followup_runtime_dependencies,program,'hand_entry_followup'),
        (_m2_rules_finality_counters.finality_counter_runtime_dependencies,program,'finality_counter'),
        (_m2_rules_target_set_result_sequences.target_set_result_sequence_runtime_dependencies,program,'target_set_result_sequence'),
        (_m2_rules_targeted_graveyard_outcomes.targeted_graveyard_outcome_runtime_dependencies,program,'targeted_graveyard_outcome'),
        (_m2_rules_graveyard_exile_branches.graveyard_exile_branch_runtime_dependencies,program,'graveyard_exile_branch'),
        (_m2_rules_graveyard_exile_tokens.graveyard_exile_token_runtime_dependencies,program,'graveyard_exile_token'),
        (_m2_rules_graveyard_exile_type_outcomes.graveyard_exile_type_outcome_runtime_dependencies,program,'graveyard_exile_type_outcomes'),
        (_m2_rules_linked_death_exile_life.death_exile_return_runtime_dependencies,program,'linked_death_exile_return'),
        (_m2_rules_target_player_sequences.target_player_sequence_runtime_dependencies,program,'target_player_sequence'),
        (_m2_rules_convoked_connive.program_dependencies,program,'convoked_connive'),
        (_m2_rules_stack_controller_payment_shapes.stack_controller_payment_scope_dependencies,program,'stack_controller_payment_scope'),
        (_m2_rules_fixed_effect_payment_shapes.fixed_payment_event_player_runtime_dependencies,program,'payment_event_player'),
        (_m2_rules_artifact_search_exchange.artifact_search_exchange_program_dependencies,program,'artifact_search_exchange'),
        *_reflexive_and_cast_event_queries(program),
        (_m2_rules_modal_node_capabilities.modal_event_runtime_dependencies,program,'modal_event'),
        (_m2_rules_fixed_resolution_mana_shapes.fixed_resolution_mana_runtime_dependencies,program,'fixed_resolution_mana'),
        (_m2_rules_special_node_shapes.special_result_trigger_runtime_dependencies,program,'special_result_trigger'),
        (_m2_rules_discarded_card_cast.discarded_card_cast_runtime_dependencies,program,'discarded_card_cast'),
        (_m2_rules_state_triggers.state_trigger_runtime_dependencies,program,'state_trigger'),
        (_m2_rules_received_damage_events.received_damage_runtime_dependencies,program,'received_damage'),
        (_m2_rules_designation_events.designation_event_runtime_dependencies,program,'designation_event'),
        (_m2_rules_room_unlock.room_runtime_dependencies,program,'room'),
        (_m2_source_entry_cast_information.source_entry_cast_program_dependencies,program,'source_entry_cast'),
        (_m2_rules_tribute.tribute_condition_dependencies,program,'tribute_entry'),
        (_m2_rules_graveyard_return_choices.graveyard_return_choice_runtime_dependencies,program,'graveyard_return_choice'),
        (_m2_rules_targeted_graveyard_exile.targeted_graveyard_exile_runtime_dependencies,program,'targeted_graveyard_exile'),
        (_scheduled_and_day_night_runtime_dependencies,program,'scheduled_player_departure'),
        (_m2_rules_additional_beginning.additional_beginning_runtime_dependencies,program,'additional_beginning'),
        (_m2_rules_additional_end_step.additional_end_step_runtime_dependencies,program,'additional_end_step'),
        (_m2_triggered_mana_model.fixed_triggered_mana_runtime_dependencies,program,'fixed_triggered_mana'),
    ):
        try:required.update(resolver(value))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_{label}:invalid:{exc}')
    return required,blockers


def _intrinsic_spell_face_dependencies(coverage):
    return {capability for marker, capability in (
        (ADVENTURE_COVERAGE, ADVENTURE_CAPABILITY), (OMEN_COVERAGE, OMEN_CAPABILITY),
    ) if marker in coverage}


def _characteristic_quantity_runtime_requirements(program, values):
    if not _MODS_LOADED:
        _load_lazy_modules()

    required = set(_m2_characteristic_fragments.characteristic_quantity_capabilities((*values, program.event_condition)))
    blockers = set()
    try:
        _m2_rules_live_modifier_quantities.validate_chosen_color_definition_program(program, required)
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_color_definition:invalid:{exc}")
    return required, blockers


def _fixed_damage_value_runtime_requirements(program, required, blockers):
    """Check the runtime owners for fixed and announced damage results."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    try:
        required.update(_m2_rules_enchantment_loyalty_results.loyalty_result_runtime_dependencies(program))

        required.update(_m2_rules_announced_three_target_damage.program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_loyalty_damage:invalid:{exc}")
    try:
        required.update(_m2_rules_fixed_dual_damage.fixed_dual_damage_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_fixed_target_controller_damage:invalid:{exc}')
    try:
        required.update(_m2_rules_combat_player_creature_damage.combat_player_creature_damage_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_combat_player_creature_damage:invalid:{exc}")

def _turn_damage_value_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    for name, resolve in (
        ("turn_damage_prevention", _m2_rules_damage_capability_shapes.turn_damage_prevention_runtime_dependencies),
        ("turn_damage_recovery", _m2_rules_damage_capability_shapes.turn_damage_recovery_runtime_dependencies),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{name}:invalid:{exc}")


def _value_runtime_requirements(program):
    """Infer the existing minima for typed values and their public predicates."""
    if not _MODS_LOADED:
        _load_lazy_modules()

    values = (program.effects, program.handlers, program.target_schema, program.cost_schema)
    required, blockers = _characteristic_quantity_runtime_requirements(program, values)
    try:
        required.update(_m2_rules_apnap_counter_attack_truce.counter_attack_truce_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_apnap_counter_attack_truce:invalid:{exc}")
    try:required.update(_m2_rules_event_optional_draw_shapes.event_optional_draw_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_event_optional_draw:invalid:{exc}')
    try:
        required.update(_m2_rules_public_life_gain_scopes.public_life_gain_runtime_dependencies(program))
        required.update(_m2_rules_fixed_controller_effect_shapes.temporary_life_gain_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_public_life_gain:invalid:{exc}')
    _turn_damage_value_requirements(program, required, blockers)
    try:required.update(_m2_rules_target_library_shuffle.target_shuffle_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_target_library_shuffle:invalid:{exc}')
    try:required.update(_m2_rules_permanent_subtype_hand_queries.permanent_subtype_hand_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_permanent_subtype_hand:invalid:{exc}')
    try:required.update(_m2_source_prevention.source_block_combat_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_source_block_combat:invalid:{exc}')
    try:required.update(_m2_rules_target_all_counter_removal.target_all_counter_variant_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_target_all_counter_variant:invalid:{exc}')
    try:required.update(_m2_rules_chosen_counter_removal.chosen_counter_removal_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:blockers.add(f'runtime_chosen_counter_removal:invalid:{exc}')
    try:
        required.update(_m2_rules_conditional_target_preparation.conditional_preparation_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_conditional_target_preparation:invalid:{exc}')
    try:
        required.update(_m2_reciprocal_power_damage.reciprocal_power_damage_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_reciprocal_power_damage:invalid:{exc}')
    try:
        required.update(_m2_rules_counter_spell_suspend.counter_suspend_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_counter_suspend:invalid:{exc}")
    try:
        required.update(_m2_rules_counter_spelljack.counter_spelljack_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_counter_spelljack:invalid:{exc}")
    try:
        required.update(_m2_rules_stack_counter_followup.stack_counter_followup_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_stack_counter_followup:invalid:{exc}")
    _fixed_damage_value_runtime_requirements(program, required, blockers)
    try:
        required.update(_m2_rules_multikicker_target_shapes.program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_multikicker_targets:invalid:{exc}")
    try:
        required.update(next_turn_effect_dependencies(program.effects))
    except ValueError as exc:
        blockers.add(f"runtime_next_turn_duration:invalid:{exc}")
    try:
        required.update(_m2_rules_grouped_tapped_merfolk.runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_grouped_tap:invalid:{exc}")
    try:
        required.update(_m2_source_tap_effect.source_tap_effect_dependencies(program.effects))
        required.update(_m2_rules_tap_state_capability_shapes.untap_runtime_dependencies(program))
    except ValueError as exc:
        blockers.add(f"runtime_source_tap_duration:invalid:{exc}")
    try:
        required.update(_m2_rules_casting_public_conditions.self_public_condition_dependencies((program.handlers, program.cost_schema)))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_self_public_condition:invalid:{exc}")

    try:
        required.update(_m2_rules_cast_name_graveyard_returns.cast_name_graveyard_return_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_typed_result_amount:invalid:{exc}")
    _typed_amount_value_runtime_requirements(program, values, required, blockers)
    try:
        required.update(_m2_rules_fixed_effect_clause_shapes.source_characteristic_tap_runtime_dependencies(program))
        required.update(fixed_resolution_characteristics_runtime_dependencies(program))
        required.update(temporary_creature_type_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_resolution_characteristics:invalid:{exc}")
    try:
        required.update(linked_ability_exile_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_linked_ability_exile:invalid:{exc}")

    try:
        required.update(_m2_rules_delayed_draw_capability_shapes.turn_creature_cast_draw_runtime_dependencies(program))
        required.update(_m2_rules_next_creature_cast_entry.next_creature_cast_entry_runtime_dependencies(program))
        required.update(_m2_rules_same_turn_life_gain_loss.runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_turn_creature_cast_draw:invalid:{exc}")
    if program.provenance.get("template_id") == _m2_rules_exile_count_reveal.TEMPLATE or any(_m2_rules_exile_count_reveal.FIELD in e for e in program.effects):
        if not _m2_rules_exile_count_reveal.closed(program):
            blockers.add("runtime_exile_count_reveal:invalid")
        required.update(_m2_rules_exile_count_reveal.DEPS)

    try:
        required.update(_m2_rules_delayed_land_untap.delayed_land_untap_runtime_dependencies(program))
    except ValueError as exc:
        blockers.add(f"runtime_delayed_land_untap:invalid:{exc}")
    try:
        required.update(fixed_target_color_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_fixed_target_color:invalid:{exc}")
    try:
        required.update(_m2_rules_defender_permission_effect.temporary_defender_permission_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_defender_permission:invalid:{exc}")

    try:
        cast_x_capabilities = cast_x_runtime_dependencies(values)
        if _m2_query_effect_amount_model.CAST_X_HALF_LIFE_DRAW_CAPABILITY in cast_x_capabilities:
            _m2_rules_cast_x_half_life_draw.validate_cast_x_half_life_draw_program(program)
        required.update(cast_x_capabilities)
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_cast_x_amount:invalid:{exc}")
    return required, blockers


def _attached_subtype_otherwise_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    if program.provenance.get("template_id") != _m2_bound_declaration_model.ATTACHED_SUBTYPE_OTHERWISE_TEMPLATE:
        return ()

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError("Complementary attached branches need both original static components")
    stats, restraint = program.handlers
    node = _m2_semantic_runtime_conditional_continuous.FixedPublicStateCharacteristicsHandler().validate(stats)
    if (node.target_kind != "attached" or node.subject_types_all != ("creature",)
            or node.abilities or node.fragments or not (node.power or node.toughness)):
        raise ValueError("A positive attached subtype supplies a fixed stat modifier")
    expected = _m2_bound_declaration_model.attached_subtype_otherwise_restrictions(node.source_condition)
    fragment = restraint.get("fragment", {})
    if (restraint.get("handler_id") != _m2_bound_declaration_model.BOUND_DECLARATION_HANDLER
            or fragment.get("kind") != "bound_static_declaration_rules"
            or _m2_bound_declaration_model.BoundStaticDeclarationRulesSpec.from_dict(fragment.get("value")) != expected):
        raise ValueError("The negative branch must prohibit attack and block on the complementary attached creature")
    return tuple(sorted({"continuous.attached.fixed_characteristics", *expected.required_capabilities()}))


def _fixed_keywords_and_color_protection_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    if program.provenance.get("template_id") != _m2_compiler_attached_ability_templates.FIXED_KEYWORDS_AND_COLOR_PROTECTION_TEMPLATE:
        return ()
    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError("Fixed keywords and color protection require both original static grants")
    ordinary, protected = program.handlers
    if (ordinary.get("handler_id") != "continuous.ability.fixed-query-keyword-grant.v1"
            or protected.get("handler_id") != "continuous.ability.fixed-query-protection-grant.v2"
            or ordinary.get("condition") != protected.get("condition")):
        raise ValueError("Fixed keywords and color protection must govern the same current recipients")
    return ("continuous.ability.fixed_query_keyword_grant", "protection.typed.debt")


def _turn_source_enchantment_creature_keywords_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    if program.provenance.get("template_id") != _m2_compiler_conditional_granted_ability_templates.TURN_SOURCE_ENCHANTMENT_CREATURE_KEYWORDS_TEMPLATE:
        return ()

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None
            or program.cost_schema is not None or program.effects
            or any("recipient" in item for item in program.handlers)):
        raise ValueError("Conditional source and enchantment-creature grants require both original static branches")
    handler = _m2_semantic_runtime_conditional_continuous.ConditionalTypedKeywordHandler()
    source, others = (handler.validate(item) for item in program.handlers)
    controller_turn = _m2_continuous_conditions.FixedPublicStateConditionSpec(_m2_continuous_conditions.FixedPublicStateConditionKind.CONTROLLER_TURN)
    if (source.source_condition != controller_turn or others.source_condition != controller_turn
            or source.target_kind != "source" or others.target_kind != "fixed_query"
            or others.target_controller != "source_controller" or not others.exclude_source
            or others.predicate != _m2_object_predicate.ObjectQuerySpec(zones=("battlefield",), types_all=("creature", "enchantment"))):
        raise ValueError("The current controller turn grant requires disjoint source and enchantment-creature recipients")
    if (source.power or source.toughness or others.power or others.toughness
            or source.abilities != others.abilities or source.fragments != others.fragments):
        raise ValueError("Conditional source and enchantment creatures require the same complete typed keyword list")
    return handler.capability_dependencies


def _controller_player_and_permanent_hexproof_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    template = program.provenance.get("template_id")
    if template not in {_m2_compiler_player_target_protection_nodes.PLAYER_HUMAN_HEXPROOF_TEMPLATE, _m2_compiler_player_target_protection_nodes.PLAYER_PLANESWALKER_CREATURE_HEXPROOF_TEMPLATE}:
        return ()

    battlefield = ("battlefield",)
    if template == _m2_compiler_player_target_protection_nodes.PLAYER_HUMAN_HEXPROOF_TEMPLATE:
        expected = ((_m2_object_predicate.ObjectQuerySpec(zones=battlefield, subtypes_all=("human",)), False),)
    else:
        expected = (
            (_m2_object_predicate.ObjectQuerySpec(zones=battlefield, types_all=("planeswalker",)), False),
            (_m2_object_predicate.ObjectQuerySpec(zones=battlefield, types_all=("creature",)), True),
        )
    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != len(expected) + 1 or program.target_schema is not None
            or program.cost_schema is not None or program.effects):
        raise ValueError("Compound Hexproof requires a player grant and every original permanent grant")
    player, *permanents = program.handlers
    player_handler = _m2_semantic_runtime_player_target_protection.PlayerTargetProtectionHandler()
    if player_handler.validate(player) != "hexproof":
        raise ValueError("Compound Hexproof requires player Hexproof")
    permanent_handler = _m2_semantic_runtime_continuous_components.FixedQueryKeywordGrantHandler()
    for item, (predicate, exclude_source) in zip(permanents, expected):
        node = permanent_handler.validate(item)
        if (node.target_controller != "source_controller" or node.predicate != predicate
                or node.exclude_source != exclude_source or node.abilities != ("Hexproof",) or node.fragments):
            raise ValueError("Compound Hexproof requires the original controlled permanent queries and source exclusion")
    return (*player_handler.capability_dependencies, *permanent_handler.capability_dependencies,
            "target.protection.hexproof_permanent")


def _controller_turn_player_and_source_hexproof_runtime_dependencies(program):
    if not _MODS_LOADED:
        _load_lazy_modules()

    if program.provenance.get("template_id") != _m2_compiler_player_target_protection_nodes.TURN_PLAYER_AND_SOURCE_HEXPROOF_TEMPLATE:
        return ()

    if ((program.event, program.active_zone) != ("characteristics.evaluate", "battlefield")
            or len(program.handlers) != 2 or program.target_schema is not None
            or program.cost_schema is not None or program.effects or "recipient" in program.handlers[1]):
        raise ValueError("Turn-scoped Hexproof requires both player and source grants")
    player, source = program.handlers
    player_handler = _m2_semantic_runtime_player_target_protection.ControllerTurnPlayerHexproofHandler()
    player_handler.validate(player)
    node = _m2_semantic_runtime_conditional_continuous.FixedPublicStateCharacteristicsHandler().validate(source)
    if (node.source_condition != _m2_semantic_runtime_player_target_protection.CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION
            or node.target_kind != "source" or node.abilities != ("Hexproof",)
            or node.power or node.toughness or node.fragments):
        raise ValueError("Turn-scoped Hexproof requires the same current controller turn on the source")
    return (*player_handler.capability_dependencies, "target.protection.hexproof_permanent")


def _declaration_rule_runtime_requirements(program, required, blockers):
    """Aggregate independent declaration owners without changing their diagnostics."""
    if not _MODS_LOADED:
        _load_lazy_modules()

    _m1_event_subscription_requirements.collect_bound_result_runtime_requirements(program, required, blockers)

    for resolver, label in (
        *_m1_turn_result_requirements.turn_result_runtime_resolvers(),
        (_m2_declaration_condition_runtime.defending_player_rad_block_dependencies, "defending_player_rad_block"),
        (source_block_pair_runtime_dependencies, 'source_block_pair'),
        (_m2_rules_temporary_declaration_restrictions.source_controlled_block_program_dependencies, 'source_controlled_block'),
        (_m2_rules_counter_placement_blocking.counter_placement_blocking_program_dependencies, "counter_placement_blocking"),
        (_m2_rules_time_travel.time_travel_program_dependencies, "time_travel"),
        (_m2_rules_controlled_arrival_proliferate.controlled_arrival_proliferate_program_dependencies, "controlled_arrival_proliferate"),
        (_m2_rules_echo_capability_shapes.discard_echo_runtime_dependencies, "discard_echo"),
        (_m2_rules_source_counter_reflexive.source_counter_reflexive_runtime_dependencies, 'source_counter_reflexive'),
        (_m2_rules_third_resolved_source_trigger.third_source_trigger_runtime_dependencies, 'third_source_trigger'),
        (_m2_rules_attack_counter_unblockable.attack_counter_unblockable_runtime_dependencies, 'attack_counter_unblockable'),
        (fixed_blocker_runtime_dependencies, 'fixed_blocker'),
        (_m2_rules_match_outcome_restrictions.match_outcome_restriction_runtime_dependencies, "match_outcome_restriction"),
        (_m2_semantic_runtime_untap_steps.static_extra_turn_skip_dependencies, "static_extra_turn_skip"),
        (_m2_rules_equipped_planeswalker.equipped_damage_runtime_dependencies, "equipped_planeswalker_combat_loyalty"),
        (_m2_rules_equipment_unattach_protection.equipment_unattach_protection_runtime_dependencies, "equipment_unattachment_protection"),
        (_m2_rules_loyalty_attachment.loyalty_attachment_runtime_dependencies, "loyalty_attachment"),
        (_m2_rules_transform_opponent_win.victory_runtime_dependencies, "upkeep_game_win"),
        (_m2_rules_variable_library_selection_shapes.devotion_library_win_runtime_dependencies, "devotion_library_win"),
        (_m2_rules_variable_library_selection_shapes.combat_damage_creature_land_runtime_dependencies, "combat_damage_creature_land"),
        (_m2_rules_variable_library_selection_shapes.kicked_land_count_selection_runtime_dependencies, "kicked_land_count_selection"),
        (_m2_rules_temporary_all_blockers.temporary_all_blocker_runtime_dependencies, 'temporary_all_blocker'),
        (_m2_rules_temporary_attack_requirements.temporary_attack_requirement_runtime_dependencies, 'temporary_attack_requirement'),
        (_m2_rules_temporary_attack_requirements.created_token_combat_attack_program_dependencies, "created_token_combat_attack_requirement"),
        (_m2_rules_next_turn_attack_restrictions.directional_attack_runtime_dependencies, 'directional_attack_restriction'),
        (_m2_rules_temporary_attack_requirements.goad_chapter_program_dependencies, 'goad_chapter'),
        (_m2_rules_fixed_effect_clause_shapes.shared_damage_attack_runtime_dependencies, "shared_damage_attack_requirement"),
        (_m2_rules_linked_entry_opponent.linked_entry_opponent_runtime_dependencies, "linked_entry_opponent"),
        (_m2_linked_card_type.linked_card_type_protection_runtime_dependencies, "linked_card_type_protection"),
        (_m2_rules_chosen_color_target_shapes.linked_color_protection_runtime_dependencies, "linked_color_protection"),
        (_m2_rules_chosen_counter_placement.chosen_counter_placement_program_dependencies, "chosen_counter_placement"),
        (_m2_rules_controlled_attachment_batch.controlled_attachment_set_runtime_dependencies, "controlled_attachment_set"),
        (_m2_rules_creature_stat_counter_set.other_creature_stat_counter_runtime_dependencies, "other_creature_stat_counter_set"),
        (_m2_rules_captured_draw_keyword_grant.captured_draw_keyword_grant_program_dependencies, "captured_draw_keyword_grant"),
        (_m2_maximum_hand_size.linked_maximum_runtime_dependencies, "linked_player_maximum"),
        (_attached_subtype_otherwise_runtime_dependencies, "attached_subtype_otherwise"),
        (_fixed_keywords_and_color_protection_runtime_dependencies, "fixed_keywords_and_color_protection"),
        (_m2_rules_nonhuman_undying_anthem.nonhuman_undying_anthem_runtime_dependencies, "nonhuman_undying_anthem"),
        (_m2_rules_opponent_blight.opponent_blight_program_dependencies, "opponent_blight"),
        (_turn_source_enchantment_creature_keywords_runtime_dependencies, "turn_source_enchantment_creature_keywords"),
        (_controller_player_and_permanent_hexproof_runtime_dependencies, "controller_player_and_permanent_hexproof"),
        (_controller_turn_player_and_source_hexproof_runtime_dependencies, "controller_turn_player_and_source_hexproof"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f'runtime_{label}:invalid:{exc}')


def _dynamic_reference_runtime_requirements(program):
    """Gather announced targets, live dealer references and public query minima."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    required = set()
    blockers = set()

    try:
        required.update(_m2_rules_damage_capability_shapes.dealt_damage_life_gain_runtime_dependencies(program))
        required.update(_m2_rules_excess_damage_treasure.excess_treasure_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_dealt_life_gain:invalid:{exc}")

    try:
        required.update(_m2_rules_experience_results.experience_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_experience_results:invalid:{exc}")
    for name, resolver in (
        ("owned_graveyard_quest_counter", _m2_rules_optional_counter_capability_shapes.owned_graveyard_quest_counter_runtime_dependencies),
        ("controlled_combat_quest_counter", _m2_rules_optional_counter_capability_shapes.controlled_combat_quest_counter_runtime_dependencies),
        ("opponent_end_step_zero_life_counter", _m2_rules_opponent_end_step_zero_life_counter.program_dependencies),
    ):
        try:
            required.update(resolver(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{name}:invalid:{exc}")
    try:
        required.update(_m2_rules_target_creature_power_results.target_creature_power_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_target_creature_power:invalid:{exc}')
    try:required.update(_m2_rules_cumulative_graveyard_upkeep.cumulative_graveyard_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_graveyard_upkeep:invalid:{exc}')
    try:required.update(_m2_rules_attachment_source_return.attachment_source_return_runtime_dependencies(program))
    except (ValueError, TypeError) as exc:blockers.add(f'runtime_attachment_source_return:invalid:{exc}')
    try:required.update(_m2_rules_cumulative_effect_cost_upkeep.cumulative_effect_cost_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_upkeep_effect_cost:invalid:{exc}')
    try:required.update(_m2_rules_cumulative_alternative_mana_upkeep.cumulative_alternative_mana_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_alternative_mana_upkeep:invalid:{exc}')
    try:required.update(_m2_rules_cumulative_counter_upkeep.cumulative_counter_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_cumulative_counter_upkeep:invalid:{exc}')
    try:required.update(_m2_rules_cumulative_object_upkeep.cumulative_object_upkeep_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_cumulative_object_upkeep:invalid:{exc}')
    try:required.update(_m2_rules_source_counter_cast_value.source_counter_cast_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_source_counter_cast:invalid:{exc}')
    try: required.update(_m2_rules_event_outcome_shapes.event_outcome_runtime_dependencies(program))
    except (TypeError,ValueError) as exc: blockers.add(f'runtime_event_outcome:invalid:{exc}')
    try:
        required.update(_m2_rules_stack_target_change_shapes.single_stack_target_change_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_stack_target_change:invalid:{exc}')
    try:required.update(_m2_rules_stack_spell_copy_shapes.qualified_stack_copy_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_qualified_stack_copy:invalid:{exc}')

    for owner, resolver in (
        ("defender_land_reveal", _m2_rules_defender_land_reveal.program_dependencies),
        ("defending_player_top_exile", _m2_rules_defending_player_top_exile.defending_player_top_exile_program_dependencies),
        ("land_entry_top_exile", _m2_rules_land_entry_library_exile.land_entry_top_exile_program_dependencies),
        ("combat_damage_library_access", _m2_rules_combat_damage_library_access.combat_damage_library_program_dependencies),
        ("shuffled_top_free_play", _m2_rules_impulse_access_capability_shapes.shuffled_top_free_play_runtime_dependencies),
        ("fixed_loyalty_spell_result", _m2_rules_loyalty_spell_results.loyalty_spell_result_runtime_dependencies),
        ("additional_loyalty_permission", _m2_rules_loyalty_permission_programs.additional_loyalty_program_dependencies),
    ):
        try:
            required.update(resolver(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{owner}:invalid:{exc}")
    try:
        required.update(_m2_rules_targeted_opponent_library_top.opponent_top_exile_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_opponent_top_exile:invalid:{exc}")
    try:
        required.update(_m2_rules_fixed_counter_movement.fixed_counter_movement_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_fixed_counter_movement:invalid:{exc}")
    try:
        required.update(_m2_rules_departure_counter_transfer.departure_counter_transfer_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_departure_counter_transfer:invalid:{exc}")
    try:
        required.update(announced_target_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_target_count:invalid:{exc}')
    try:
        required.update(_m2_rules_fixed_controller_effect_shapes.player_history_life_loss_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f'runtime_player_history:invalid:{exc}')
    try:
        required.update(_m2_rules_event_damage_sources.event_damage_source_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_event_damage_source:invalid:{exc}')
    try:
        required.update(object_query_capabilities((program.effects,program.handlers,program.target_schema)))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_query:invalid:{exc}')
    return required, blockers


def _player_quantity_runtime_requirements(program,required,blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    try:
        required.update(_m2_rules_query_bound_library_search.source_death_power_search_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_source_death_power_search:invalid:{exc}")
    try:
        required.update(_m2_rules_black_devotion_library_search.black_devotion_search_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_black_devotion_search:invalid:{exc}")

    try:
        required.update(_m2_rules_controlled_land_mana_value_search.controlled_land_mana_value_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_controlled_land_mana_value_search:invalid:{exc}")
    try:
        required.update(_m2_rules_library_search_rules.repeat_plains_search_program_dependencies(program))
        required.update(_m2_semantic_choices_land_surplus.dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_repeat_plains_search:invalid:{exc}")
    """Validate independently bound public player quantities and their frames."""
    for resolver,label in ((_m2_rules_current_life_effect_amounts.current_life_program_dependencies,'current_life'),
            (_m2_rules_opponent_draw_result.opponent_draw_dependencies, 'distinct_opponent_draw'),
            (_m2_rules_owned_commander_amount.owned_commander_amount_runtime_dependencies, 'owned_commander_amount'),
            (_m2_semantic_runtime_self_entry_counters.typed_dynamic_entry_counter_runtime_dependencies, 'typed_dynamic_entry_counter'),
            (_m2_rules_source_charge_life_totals.source_charge_life_program_dependencies, 'source_charge_life_total'),
            (_m2_rules_turn_life_loss_recovery.turn_life_loss_program_dependencies,'turn_life_loss'),
            (_m2_rules_target_player_query_amounts.target_player_query_program_dependencies,'target_player_query'),
            (_m2_rules_per_player_query_life.per_player_query_life_program_dependencies,'per_player_query_life'),
            (target_hand_count_runtime_dependencies,'target_hand_count')):
        try:required.update(resolver(program))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_{label}:invalid:{exc}')


def _temporary_player_rule_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()
    try:
        required.update(_m2_rules_turn_retained_resolution_mana.fight_excess_red_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_fight_excess_red:invalid:{exc}")


    required.update(qualified_hexproof_runtime_dependencies(program))
    try:
        required.update(_m2_draw_redirect_model.temporary_draw_redirect_runtime_dependencies(program))
        required.update(_m2_rules_next_draw_replacement_shapes.next_draw_replacement_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_temporary_draw_redirect:invalid:{exc}")
    try:
        required.update(temporary_cast_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_temporary_cast_restriction:invalid:{exc}")
    try:
        required.update(_m2_rules_next_spell_payment.turn_color_spell_protection_runtime_dependencies(program))
        required.update(_m2_rules_next_spell_payment.turn_spell_source_color_protection_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_turn_color_spell_protection:invalid:{exc}")
    try:
        required.update(_m2_rules_turn_creature_target_prohibition.turn_creature_target_prohibition_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_turn_creature_target_prohibition:invalid:{exc}")


def _action_permission_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    for resolver, label in (
        (_m2_semantic_runtime_action_permissions.qualified_library_top_runtime_dependencies, "qualified_library_top"),
        (_m2_rules_library_order_shapes.paid_private_top_cycle_runtime_dependencies, "paid_private_top_cycle"),
        (_m2_rules_controller_hand_exile.controller_hand_exile_program_dependencies, "controller_hand_exile"),
        (_m2_kicker.positive_generic_kicker_runtime_dependencies, "positive_generic_kicker"),
        (_m2_rules_player_capped_land_reveal.player_capped_land_reveal_runtime_dependencies, "player_capped_land_reveal"),
        (_m2_semantic_runtime_mana_spending.tap_mana_multiplier_runtime_dependencies, "tap_mana_multiplier"),
        (_m2_rules_exert.guarded_exert_runtime_dependencies, "guarded_exert"),
        (_m2_rules_exert.other_creature_extra_combat_runtime_dependencies, "other_creature_extra_combat"),
        (_m2_extra_combat_model.protected_goad_runtime_dependencies, "protected_goad_combat"),
    ):
        try:
            required.update(resolver(program))
        except (ValueError, TypeError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


def _battlefield_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    for resolve, label in (
        (_m2_rules_prevention_component_shapes.other_creature_counter_prevention_runtime_dependencies, "other_creature_prevention_counters"),
        (_m2_rules_hideaway_library.hideaway_selection_program_dependencies, "hideaway_selection"),
        (_m2_rules_hideaway_play.hideaway_play_program_dependencies, "hideaway_play"),
        (_m2_rules_die_roll_library_depth.die_library_depth_runtime_dependencies, "die_library_depth"),
        (_m2_rules_temporary_ability_grant.combat_prevention_draw_runtime_dependencies, "combat_prevention_draw"),
        (_m2_rules_source_counter_kind_draw.source_counter_kind_draw_runtime_dependencies, "source_counter_kind_draw"),
        (_m2_rules_departing_x_reflexive.program_dependencies, "departure_x_reflexive"),
        (_m2_rules_name_stickers.program_dependencies, "source_entry_name_sticker"),
        (_m2_resolving_cast_budget_model.program_dependencies, "budgeted_hand_graveyard_cast"),
        (_m2_rules_source_mutation_damage.source_mutation_damage_runtime_dependencies, "source_mutation_damage"),
        (_m2_rules_token_creation_capability_shapes.post_entry_copy_grant_runtime_dependencies, "post_entry_copy_grant"),
        (_m2_rules_paid_entrant_artifact_copy.paid_entrant_artifact_copy_program_dependencies, "paid_entrant_artifact_copy"),
        (_m2_rules_temporary_ability_grant.temporary_combat_draw_unblockable_runtime_dependencies, "temporary_combat_draw_unblockable"),
        (_m2_rules_temporary_ability_grant.power_bounded_combat_draw_runtime_dependencies, "power_bounded_combat_draw"),
        (_m2_rules_temporary_ability_grant.indestructible_damage_counters_runtime_dependencies, "indestructible_damage_counters"),
        (_m2_rules_temporary_ability_grant.temporary_combat_firebending_runtime_dependencies, "temporary_combat_firebending"),
        (_m2_rules_untap_tap_damage_grant.untap_tap_damage_program_dependencies, "untap_tap_damage_grant"),
        (_m2_semantic_runtime_target_requirements.flagbearer_requirement_dependencies, "flagbearer_requirement"),
        (_m2_rules_activation_battlefield_grants.battlefield_grant_runtime_dependencies, "battlefield_activation_grants"),
        (_m2_end_combat_counterpart_runtime.end_combat_counterpart_runtime_dependencies, "end_combat_counterpart"),
        (_m2_rules_graveyard_aura_entry.graveyard_aura_entry_runtime_dependencies, "graveyard_aura_entry"),
        (_m1_impending.impending_program_dependencies, "impending"),
        (_m2_rules_damage_capability_shapes.noncombat_prevention_life_runtime_dependencies, "static_noncombat_prevention_life"),
        (_m2_rules_damage_capability_shapes.half_damage_prevention_runtime_dependencies, "half_damage_prevention"),
        (_m2_rules_damage_capability_shapes.controller_damage_result_life_floor_runtime_dependencies, "controller_damage_result_life_floor"),
        (_m2_rules_turn_match_outcome_protection.turn_match_outcome_runtime_dependencies, "turn_match_outcome_protection"),
        (_m2_semantic_runtime_battlefield_cascade_grants.first_exile_cascade_runtime_dependencies, "first_exile_cascade"),
        (_m2_semantic_runtime_battlefield_cascade_grants.first_treasure_cascade_runtime_dependencies, "first_treasure_cascade"),
        (_m2_semantic_runtime_static_cast_rules.controller_spell_split_second_dependencies, "controller_spell_split_second"),
        (_m2_rules_all_player_turn_rules.all_player_turn_rule_runtime_dependencies, "all_player_turn_rules"),
        (_m2_rules_main_phase_creature_cohort.creature_cohort_addendum_program_dependencies, "main_phase_creature_cohort"),
        (_m2_rules_live_modifier_quantities.controller_turn_life_loss_modifier_runtime_dependencies, "controller_turn_life_loss_modifier"),
        (_m2_rules_damage_capability_shapes.source_relative_damage_runtime_dependencies, "source_relative_damage"),
        (_m2_rules_finite_damage_redirection.finite_damage_redirection_runtime_dependencies, "finite_damage_redirection"),
        (_m2_rules_controller_damage_redirection.redirection_program_dependencies, "controller_damage_redirection"),
        (_m2_rules_grantor_damage_redirection.grantor_redirect_activation_dependencies, "grantor_redirection"),
        (_m2_rules_chosen_damage_redirection.chosen_damage_redirection_runtime_dependencies, "chosen_damage_redirection"),
        (_m2_semantic_runtime_random_hand_look.random_hand_look_runtime_dependencies, "random_hand_look"),
        (_m2_semantic_runtime_announced_unblockable_power.announced_unblockable_power2_runtime_dependencies, "announced_unblockable_power2"),
        (_m2_semantic_runtime_damage_and_controller_draw_x.damage_and_draw_x_runtime_dependencies, "damage_and_draw_x"),
        (_m2_semantic_runtime_turn_graveyard_loss.turn_graveyard_loss_runtime_dependencies, "turn_graveyard_loss"),
        (_m2_semantic_runtime_goad_draw_mana.goad_draw_add_red_runtime_dependencies, "goad_draw_add_red"),
        (_m2_semantic_runtime_roll_d4_treasure_pass_right.roll_d4_treasures_pass_right_runtime_dependencies, "roll_d4_treasures_pass_right"),
        (_m2_semantic_runtime_target_become_prepared.target_become_prepared_runtime_dependencies, "target_become_prepared"),
        (_m2_semantic_runtime_multi_zone_artifact_copy.multi_zone_artifact_copy_runtime_dependencies, "multi_zone_artifact_copy"),
        (_m2_semantic_runtime_ghost_vacuum.ghost_vacuum_runtime_dependencies, "ghost_vacuum"),
        (_m2_semantic_runtime_mass_sacrifice_reanimate_prior.mass_sac_reanimate_prior_runtime_dependencies, "mass_sac_reanimate_prior"),
        (_m2_semantic_runtime_graveyard_adventure.graveyard_adventure_runtime_dependencies, "graveyard_adventure"),
        (_m2_rules_qualified_destruction.combat_damaged_controller_destruction_runtime_dependencies, "combat_damaged_controller_destruction"),
        (_m2_rules_die_roll_draw.die_draw_hand_size_runtime_dependencies, "single_d20_draw_hand_size"),
        (_m2_rules_die_roll_token_count.die_token_count_runtime_dependencies, "die_token_count"),
        (_m2_rules_rolled_graveyard_reanimation.die_graveyard_reanimation_runtime_dependencies, "die_graveyard_reanimation"),
        (_m2_rules_rolled_combat_counters.die_counter_result_runtime_dependencies, "die_counter_result"),
        (_m2_rules_targeted_attack_die_copy.targeted_attack_die_copy_dependencies, "targeted_attack_die_copy"),
        (_m2_rules_random_opponent_damage.random_opponent_damage_runtime_dependencies, "random_opponent_damage"),
        (_m2_rules_random_activation_target.random_activation_target_runtime_dependencies, "random_activation_target"),
        (_m2_rules_current_combat_blocker_count.current_blocker_bonus_runtime_dependencies, "source_current_blocker_count"),
        (_m2_rules_defending_land_power_pump.defending_land_power_pump_runtime_dependencies, "defending_land_power_pump"),
        (_m2_rules_source_power_self_counters.runtime_dependencies, "source_power_self_counters"),
        (_m2_rules_characteristic_life_exchange.characteristic_life_exchange_program_dependencies, "characteristic_life_exchange"),
        (_m2_rules_player_life_exchange.player_life_exchange_runtime_dependencies, "player_life_exchange"),
    ):
        try:
            required.update(resolve(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")


_deck_requirement_cache: ContextVar[
    dict[bytes, tuple[frozenset[str], frozenset[str]]] | None
] = ContextVar("deck_requirement_cache", default=None)
_snapshot_l2_valid: ContextVar[bool | None] = ContextVar("snapshot_l2_valid", default=None)
_SEMANTIC_PROGRAM_TYPE = None
_SEMANTIC_PROGRAM_KEY_VALUES = None
_DESCRIPTOR_REQUIREMENTS_MOD = None

_PERSISTENT_REQUIREMENT_CACHE_MAX = 4096
_PERSISTENT_REQUIREMENT_CACHE: OrderedDict[bytes, tuple[frozenset[str], frozenset[str]]] = OrderedDict()
_PERSISTENT_REQUIREMENT_LOCK = threading.Lock()
_PERSISTENT_REQUIREMENT_HITS = 0
_PERSISTENT_REQUIREMENT_MISSES = 0
_PERSISTENT_REQUIREMENT_BYPASSES = 0

_L2_GUARD_STATE: tuple[
    Any,
    tuple[Any, ...],
    Any,
    tuple[Any, ...],
    tuple[tuple[dict[str, Any], Any, tuple[Any, ...]], ...],
    tuple[tuple[dict[str, Any], str, Any], ...],
] | None = None

_L2_IGNORED_GLOBAL_NAMES = frozenset({
    "_deck_requirement_cache",
    "_snapshot_l2_valid",
    "_SEMANTIC_PROGRAM_TYPE",
    "_SEMANTIC_PROGRAM_KEY_VALUES",
    "_DESCRIPTOR_REQUIREMENTS_MOD",
    "_PERSISTENT_REQUIREMENT_CACHE_MAX",
    "_PERSISTENT_REQUIREMENT_CACHE",
    "_PERSISTENT_REQUIREMENT_LOCK",
    "_PERSISTENT_REQUIREMENT_HITS",
    "_PERSISTENT_REQUIREMENT_MISSES",
    "_PERSISTENT_REQUIREMENT_BYPASSES",
    "_L2_GUARD_STATE",
    "_L2_IGNORED_GLOBAL_NAMES",
    "_L2_IGNORED_ATTR_PREFIXES",
    "_L2_EXTRA_MODULE_NAMES",
    "_STOCK_COLLECT_DYNAMIC",
    "_STOCK_COLLECT_DYNAMIC_CODE",
    "_STOCK_PROGRAM_DYNAMIC",
    "_STOCK_PROGRAM_DYNAMIC_CODE",
})
_L2_IGNORED_ATTR_PREFIXES = (
    "_PERSISTENT_",
    "_TRUST_CLOSURE_",
    "_L2_",
    "_CACHE",
    "_deck_",
    "_snapshot_",
    "_DECODED_SHAPES",
    "_DESCRIPTOR_CACHE",
)
_L2_EXTRA_MODULE_NAMES = frozenset({
    "quorune.object_predicate",
    "quorune.next_turn_effect",
    "quorune.adventure",
    "quorune.cast_face_offers",
    "quorune.omen",
    "quorune.targeted_spell_costs",
    "quorune.multikicker_result_amounts",
    "quorune.mana_spent_amounts",
    "quorune.activation_mana_cost",
    "quorune.protection_attachment_exceptions",
    "quorune.qualified_hexproof",
    "quorune.query_effect_amount_model",
    "quorune.emblem_program_model",
    "quorune.compiler.attached_ability_templates",
    "quorune.compiler.conditional_granted_ability_templates",
    "quorune.compiler.player_target_protection_nodes",
})


def _get_program_accessors():
    global _SEMANTIC_PROGRAM_TYPE, _SEMANTIC_PROGRAM_KEY_VALUES
    program_type = _SEMANTIC_PROGRAM_TYPE
    if program_type is None:
        from ..semantics import SemanticProgram

        program_type = SemanticProgram
        _SEMANTIC_PROGRAM_KEY_VALUES = attrgetter(*SemanticProgram.__slots__)
        _SEMANTIC_PROGRAM_TYPE = program_type
    return program_type, _SEMANTIC_PROGRAM_KEY_VALUES


def _program_digest(program) -> bytes | None:
    program_type, key_values = _get_program_accessors()
    if type(program) is not program_type:
        return None
    # SemanticProgram is mutable. Key every slot's complete current content
    # so even a changed nested result cannot use the earlier requirements.
    try:
        raw = marshal.dumps(key_values(program), 2)
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(raw).digest()


def _descriptor_mods_loaded() -> bool:
    global _DESCRIPTOR_REQUIREMENTS_MOD
    mod = _DESCRIPTOR_REQUIREMENTS_MOD
    if mod is None:
        from . import descriptor_requirements as mod
        _DESCRIPTOR_REQUIREMENTS_MOD = mod
    return bool(getattr(mod, "_MODS_LOADED", False))


def _collect_seed_module_names(seed_modules) -> set[str]:
    names: set[str] = set()
    for mod in seed_modules:
        mod_dict = getattr(mod, "__dict__", None)
        if type(mod_dict) is not dict:
            continue
        for attr, val in tuple(mod_dict.items()):
            if attr.startswith("__") or attr.startswith(_L2_IGNORED_ATTR_PREFIXES):
                continue
            mod_name = getattr(val, "__name__", None)
            if type(val).__name__ == "module" and isinstance(mod_name, str) and mod_name.startswith("quorune."):
                names.add(mod_name)
                continue
            owner_name = getattr(val, "__module__", None)
            if isinstance(owner_name, str) and owner_name.startswith("quorune."):
                names.add(owner_name)
    return names


def _build_l2_guard_state():
    rr_globals = tuple(
        (k, v)
        for k, v in globals().items()
        if not k.startswith("__") and k not in _L2_IGNORED_GLOBAL_NAMES
    )
    this_name = __name__
    seed_modules = [sys.modules[this_name]]
    for sibling in (
        "quorune.card_programs.descriptor_requirements",
        "quorune.card_programs.cost_runtime_requirements",
        "quorune.card_programs.typed_amount_requirements",
        "quorune.card_programs.event_subscription_requirements",
        "quorune.card_programs.zone_result_runtime_requirements",
        "quorune.card_programs.independent_seat_runtime_requirements",
    ):
        mod = sys.modules.get(sibling)
        if mod is not None:
            seed_modules.append(mod)
    target_names = _collect_seed_module_names(seed_modules)
    target_names.update(
        sibling for sibling in (
            "quorune.card_programs.descriptor_requirements",
            "quorune.card_programs.cost_runtime_requirements",
            "quorune.card_programs.typed_amount_requirements",
            "quorune.card_programs.event_subscription_requirements",
            "quorune.card_programs.zone_result_runtime_requirements",
            "quorune.card_programs.independent_seat_runtime_requirements",
        )
        if sibling in sys.modules
    )
    target_names.update(_L2_EXTRA_MODULE_NAMES)
    target_names.discard(this_name)

    tracked_mods = []
    mod_attrs = []
    modules = sys.modules
    for name in sorted(target_names):
        mod = modules.get(name)
        if mod is None:
            continue
        tracked_mods.append((name, mod))
        mod_dict = getattr(mod, "__dict__", None)
        if type(mod_dict) is not dict:
            continue
        is_descriptor = name == "quorune.card_programs.descriptor_requirements"
        for attr, val in tuple(mod_dict.items()):
            if attr.startswith("__") or attr.startswith(_L2_IGNORED_ATTR_PREFIXES):
                continue
            if is_descriptor or callable(val) or type(val) in (bool, str, tuple, frozenset):
                mod_attrs.append((mod_dict, attr, val))
    g_keys = tuple(k for k, _ in rr_globals)
    g_vals = tuple(v for _, v in rr_globals)
    g_getter = itemgetter(*g_keys) if len(g_keys) >= 2 else None

    m_keys = tuple(k for k, _ in tracked_mods)
    m_vals = tuple(v for _, v in tracked_mods)
    m_getter = itemgetter(*m_keys) if len(m_keys) >= 2 else None

    by_dict: dict[int, tuple[dict[str, Any], list[str], list[Any]]] = {}
    for mod_dict, attr, val in mod_attrs:
        entry = by_dict.get(id(mod_dict))
        if entry is None:
            by_dict[id(mod_dict)] = (mod_dict, [attr], [val])
        else:
            entry[1].append(attr)
            entry[2].append(val)
    grouped_multi = []
    grouped_single = []
    for mod_dict, attrs, vals in by_dict.values():
        if len(attrs) == 1:
            grouped_single.append((mod_dict, attrs[0], vals[0]))
        else:
            grouped_multi.append((mod_dict, itemgetter(*attrs), tuple(vals)))
    return g_getter, g_vals, m_getter, m_vals, tuple(grouped_multi), tuple(grouped_single)


def _check_rr_globals_valid() -> bool:
    state = _L2_GUARD_STATE
    if state is None:
        return False
    if (
        _collect_dynamic_runtime_requirements is not _STOCK_COLLECT_DYNAMIC
        or getattr(_collect_dynamic_runtime_requirements, "__code__", None) is not _STOCK_COLLECT_DYNAMIC_CODE
    ):
        return False
    g_getter = state[0]
    if g_getter is None:
        return False
    try:
        return all(map(is_, g_getter(globals()), state[1]))
    except KeyError:
        return False


def _check_persistent_cache_valid_full() -> bool:
    state = _L2_GUARD_STATE
    if state is None:
        return False
    if not _check_rr_globals_valid():
        return False
    m_getter = state[2]
    try:
        if m_getter is not None and not all(map(is_, m_getter(sys.modules), state[3])):
            return False
        for mod_dict, getter, expected_vals in state[4]:
            if not all(map(is_, getter(mod_dict), expected_vals)):
                return False
        for mod_dict, attr, expected_val in state[5]:
            if mod_dict[attr] is not expected_val:
                return False
    except KeyError:
        return False
    return True


def _init_l2_guard_if_ready() -> bool:
    global _L2_GUARD_STATE
    if _L2_GUARD_STATE is not None:
        return _check_persistent_cache_valid_full()
    if not _MODS_LOADED or not _descriptor_mods_loaded():
        return False
    if (
        _collect_dynamic_runtime_requirements is not _STOCK_COLLECT_DYNAMIC
        or getattr(_collect_dynamic_runtime_requirements, "__code__", None) is not _STOCK_COLLECT_DYNAMIC_CODE
    ):
        return False
    _L2_GUARD_STATE = _build_l2_guard_state()
    return True


def persistent_requirements_cache_valid() -> bool:
    """Return True iff persistent requirement memoization matches live modules."""
    if _L2_GUARD_STATE is None:
        return False
    if _deck_requirement_cache.get() is not None:
        return _snapshot_l2_valid.get() is True and _check_rr_globals_valid()
    return _check_persistent_cache_valid_full()


def requirement_cache_stats() -> dict[str, int]:
    """Return a snapshot of persistent requirement cache counters."""
    with _PERSISTENT_REQUIREMENT_LOCK:
        size = len(_PERSISTENT_REQUIREMENT_CACHE)
    return {
        "hits": _PERSISTENT_REQUIREMENT_HITS,
        "misses": _PERSISTENT_REQUIREMENT_MISSES,
        "bypasses": _PERSISTENT_REQUIREMENT_BYPASSES,
        "size": size,
        "max_size": _PERSISTENT_REQUIREMENT_CACHE_MAX,
    }


def _l2_get(key: bytes) -> tuple[frozenset[str], frozenset[str]] | None:
    with _PERSISTENT_REQUIREMENT_LOCK:
        entry = _PERSISTENT_REQUIREMENT_CACHE.get(key)
        if entry is not None:
            _PERSISTENT_REQUIREMENT_CACHE.move_to_end(key)
        return entry


def _l2_put(key: bytes, value: tuple[frozenset[str], frozenset[str]]) -> None:
    with _PERSISTENT_REQUIREMENT_LOCK:
        _PERSISTENT_REQUIREMENT_CACHE[key] = value
        _PERSISTENT_REQUIREMENT_CACHE.move_to_end(key)
        while len(_PERSISTENT_REQUIREMENT_CACHE) > _PERSISTENT_REQUIREMENT_CACHE_MAX:
            _PERSISTENT_REQUIREMENT_CACHE.popitem(last=False)


@contextmanager
def deck_requirement_snapshot():
    """Reuse exact program requirements within one capability-pinned deck review."""
    l2_ok = _check_persistent_cache_valid_full() if _L2_GUARD_STATE is not None else None
    token = _deck_requirement_cache.set({})
    l2_token = _snapshot_l2_valid.set(l2_ok)
    try:
        yield
    finally:
        _snapshot_l2_valid.reset(l2_token)
        _deck_requirement_cache.reset(token)


def program_dynamic_runtime_requirements(program):
    global _PERSISTENT_REQUIREMENT_HITS, _PERSISTENT_REQUIREMENT_MISSES, _PERSISTENT_REQUIREMENT_BYPASSES
    cache = _deck_requirement_cache.get()
    is_stock_collect = (
        _collect_dynamic_runtime_requirements is _STOCK_COLLECT_DYNAMIC
        and getattr(_collect_dynamic_runtime_requirements, "__code__", None) is _STOCK_COLLECT_DYNAMIC_CODE
    )
    if cache is None and not is_stock_collect:
        _PERSISTENT_REQUIREMENT_BYPASSES += 1
        return _collect_dynamic_runtime_requirements(program)

    key = _program_digest(program)
    if key is None:
        return _collect_dynamic_runtime_requirements(program)

    if cache is not None:
        cached = cache.get(key)
        if cached is not None:
            required, blockers = cached
            return set(required), set(blockers)

    l2_ok = False
    if is_stock_collect:
        if cache is not None:
            snap_ok = _snapshot_l2_valid.get()
            if snap_ok is True:
                l2_ok = _check_rr_globals_valid()
            elif snap_ok is None and _L2_GUARD_STATE is not None:
                l2_ok = _check_persistent_cache_valid_full()
                _snapshot_l2_valid.set(l2_ok)
        else:
            l2_ok = _check_persistent_cache_valid_full() if _L2_GUARD_STATE is not None else False
        if l2_ok:
            l2_cached = _l2_get(key)
            if l2_cached is not None:
                _PERSISTENT_REQUIREMENT_HITS += 1
                if cache is not None and len(cache) < 4096:
                    cache[key] = l2_cached
                return set(l2_cached[0]), set(l2_cached[1])
        else:
            _PERSISTENT_REQUIREMENT_BYPASSES += 1
    else:
        _PERSISTENT_REQUIREMENT_BYPASSES += 1

    required, blockers = _collect_dynamic_runtime_requirements(program)
    frozen = (frozenset(required), frozenset(blockers))
    if cache is not None and len(cache) < 4096:
        cache[key] = frozen
    if is_stock_collect:
        if l2_ok:
            if _check_rr_globals_valid():
                _PERSISTENT_REQUIREMENT_MISSES += 1
                _l2_put(key, frozen)
        elif _L2_GUARD_STATE is None and _MODS_LOADED and _descriptor_mods_loaded():
            if _init_l2_guard_if_ready():
                if cache is not None:
                    _snapshot_l2_valid.set(True)
                _PERSISTENT_REQUIREMENT_MISSES += 1
                _l2_put(key, frozen)
    return set(frozen[0]), set(frozen[1])


def _paid_effect_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    try:
        required.update(_m2_rules_linked_loyalty_emblem.linked_loyalty_emblem_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_linked_loyalty_emblem:invalid:{exc}")

    try:required.update(_m2_rules_commander_entry_counter_riders.program_dependencies(program))
    except (KeyError,TypeError,ValueError) as exc:blockers.add(f"runtime_commander_entry_counter_riders:invalid:{exc}")
    try:
        required.update(paid_mana_resolution_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_paid_mana_resolution:invalid:{exc}')
    try:
        required.update(paid_color_entry_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_paid_color_entry:invalid:{exc}')
    try:
        required.update(reconfigure_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_reconfigure:invalid:{exc}')


@decoded_effect_shapes()
@descriptor_requirement_snapshot()
def _collect_dynamic_runtime_requirements(program):
    if not _MODS_LOADED:
        _load_lazy_modules()
    try:
        fused=_m2_rules_fuse_shapes.fuse_runtime_requirements(program)
        if fused is not None and 'fused_spell_resolution' in program.coverage:return fused
    except (TypeError,ValueError) as exc:return {'casting.method.fuse'},{f'runtime_fuse:invalid:{exc}'}
    required,blockers=_event_query_runtime_requirements(program)
    collect_additional_zone_runtime_requirements(program, required, blockers)

    try:
        required.update(_m2_rules_variable_private_draw.hand_program_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_hand_draw:invalid:{exc}")


    for check in (_m2_rules_cast_hand_refill.program_dependencies, _m2_rules_matching_discard_counter.program_dependencies, _m2_rules_controller_end_step_hand_refill.program_dependencies,
                  _m2_rules_controller_step_hand_refill.UPKEEP_HAND_REFILL.program_dependencies, _m2_rules_resolved_land_name.program_dependencies):
        try:
            required.update(check(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_cast_hand_refill_or_matching_discard:invalid:{exc}")
    _battlefield_runtime_requirements(program, required, blockers)
    try:required.update(_m2_rules_colored_hand_reveals.colored_hand_reveal_program_dependencies(program))
    except (ValueError,TypeError,KeyError) as exc:blockers.add(f'runtime_colored_hand_reveal:invalid:{exc}')
    _player_quantity_runtime_requirements(program,required,blockers)
    try:required.update(_m2_rules_target_land_type.target_land_type_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_target_land_type:invalid:{exc}')
    try:required.update(_m2_rules_graveyard_recycling.graveyard_recycling_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_graveyard_recycling:invalid:{exc}')
    try:
        required.update(_m2_preparation.preparation_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_source_preparation:invalid:{exc}")
    required.update(_intrinsic_spell_face_dependencies(program.coverage))
    value_requirements, value_blockers = _value_runtime_requirements(program)
    required.update(value_requirements)
    blockers.update(value_blockers)
    try:required.update(city_activation_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_city_activation:invalid:{exc}')
    try:required.update(paid_graveyard_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_paid_graveyard:invalid:{exc}')
    if fused is not None:
        required.update(fused[0]);blockers.update(fused[1])
    try:required.update(nonmana_equip_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_nonmana_equip:invalid:{exc}')
    try:required.update(token_prowess_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_token_prowess:invalid:{exc}')
    try:required.update(compiled_emblem_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_emblem_program:invalid:{exc}')
    try:required.update(nonmana_buyback_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_nonmana_buyback:invalid:{exc}')
    _declaration_rule_runtime_requirements(program, required, blockers)
    _m1_independent_seat_runtime_requirements.independent_seat_runtime_requirements(program, required, blockers)

    _m2_rules_occurrence_object_results.collect_occurrence_runtime_requirements(program, required, blockers)
    try:required.update(keyword_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_attached_keyword:invalid:{exc}')
    _temporary_player_rule_requirements(program, required, blockers)
    _action_permission_runtime_requirements(program, required, blockers)
    try:required.update(random_graveyard_return_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_random_graveyard_return:invalid:{exc}')
    _zone_move_runtime_requirements(program, required, blockers)
    try:required.update(closed_effect_program_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_closed_effect_program:invalid:{exc}')
    try:required.update(activation_restriction_runtime_dependencies(program))
    except (ValueError,TypeError) as exc:blockers.add(f'runtime_boast:invalid:{exc}')
    try:
        required.update(attached_protection_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_attached_protection:invalid:{exc}')
    try:
        required.update(provoke_program_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_provoke:invalid:{exc}')
    return _cost_and_resolution_runtime_requirements(program, required, blockers)


def _cost_and_resolution_runtime_requirements(program, required, blockers):
    if not _MODS_LOADED:
        _load_lazy_modules()

    # An Emerge handler has a common envelope but its sacrifice quality
    # determines the minimum dependencies, even for stored programs.
    try:
        emerge = _m2_semantic_runtime_emerge.emerge_program_spec(program)
        if emerge is not None:
            required.update(emerge.capabilities)
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_emerge:invalid:{exc}")

    try:
        required.update(_m2_rules_announced_artifact_copy.paid_graveyard_copy_program_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(str(exc))
    _paid_effect_runtime_requirements(program, required, blockers)
    cost_required, cost_blockers = _cost_metric_runtime_requirements(program)
    required.update(cost_required)
    blockers.update(cost_blockers)
    try:
        required.update(source_fixed_protection_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_fixed_protection:invalid:{exc}')
    try:
        required.update(source_protection_choice_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_protection_choice:invalid:{exc}')

    try:
        required.update(_m2_rules_temporary_target_interaction_shapes.land_count_sign_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_land_count_sign:invalid:{exc}")

    try:
        required.update(_m2_rules_temporary_target_interaction_shapes.chosen_color_target_grants_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_color_target_grants:invalid:{exc}")
    try:
        required.update(_m2_rules_temporary_target_interaction_shapes.chosen_card_type_protection_runtime_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_card_type_protection:invalid:{exc}")
    try:
        required.update(source_keyword_choice_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_source_keyword_choice:invalid:{exc}')
    try:
        required.update(activation_mana_option_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_activation_mana_options:invalid:{exc}')
    try:
        required.update(any_source_counter_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_any_source_counter_cost:invalid:{exc}')
    try:
        required.update(selected_counter_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_selected_counter_cost:invalid:{exc}')
    try:
        required.update(characteristic_set_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_target_characteristics:invalid:{exc}')
    try:
        required.update(mana_color_amount_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_spent_mana_color_amount:invalid:{exc}')
    try:
        required.update(multikicker_amount_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_multikicker_amount:invalid:{exc}')
    try:
        required.update(self_target_reduction_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_self_target_reduction:invalid:{exc}')
    reference_required, reference_blockers = _dynamic_reference_runtime_requirements(program)
    required.update(reference_required)
    blockers.update(reference_blockers)
    try:
        required.update(dynamic_additional_cast_cost_dependencies(program.cost_schema))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_cast_cost:invalid:{exc}')

    try:
        required.update(_m2_rules_opponent_caster_discard_payment.caster_discard_payment_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_caster_discard_payment:invalid:{exc}")
    try:
        required.update(bound_resolution_condition_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_same_target_replacement:invalid:{exc}')
    try:
        required.update(temporary_keyword_removal_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_temporary_keyword_removal:invalid:{exc}')
    try:
        required.update(increment_runtime_dependencies(program))
        required.update(paid_cast_power_runtime_dependencies(program))
    except (TypeError,ValueError) as exc:
        blockers.add(f'runtime_increment:invalid:{exc}')
    return required,blockers


_STOCK_COLLECT_DYNAMIC = _collect_dynamic_runtime_requirements
_STOCK_COLLECT_DYNAMIC_CODE = _collect_dynamic_runtime_requirements.__code__
_STOCK_PROGRAM_DYNAMIC = program_dynamic_runtime_requirements
_STOCK_PROGRAM_DYNAMIC_CODE = program_dynamic_runtime_requirements.__code__
