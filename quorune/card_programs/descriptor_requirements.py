from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
import marshal
from typing import Any
from ..suspect_model import SUSPECT_OPERATION
from ..permanent_designations import HARNESS_OPERATION
from ..fixed_top_exile import CHOSEN_IMPULSE_GRANT_FIELD
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, DERIVED_CHARACTERISTIC_CAPABILITY, DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION,
    INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS, TARGET_CARD_TYPE_ADDITION_VERSIONS, fixed_resolution_characteristic_instruction,
    GRANTED_LAND_ANIMATION_VERSION, INDEFINITE_TARGET_LAND_ANIMATION_VERSION,
)


_MODS_LOADED = False
_m_rules_airbend: Any = None
_m_rules_graveyard_exile_branches: Any = None
_m_opponent_discard_entry_model: Any = None
_m_rules_graveyard_exile_tokens: Any = None
_m_rules_graveyard_exile_type_outcomes: Any = None
_m_rules_targeted_graveyard_outcomes: Any = None
_m_rules_graveyard_card_results: Any = None
_m_rules_targeted_exile_token_results: Any = None
_m_rules_opponent_exile_draw_results: Any = None
_m_rules_affected_library_search_batch: Any = None
_m_rules_land_play_permissions: Any = None
_m_rules_library_top_turn_life_play: Any = None
_m_rules_temporary_cast_timing: Any = None
_m_regeneration: Any = None
_m_rules_destruction_result_model: Any = None
_m_rules_delayed_land_untap: Any = None
_m_rules_main_phase_combats: Any = None
_m_rules_exile_count_reveal: Any = None
_m_extra_combat_model: Any = None
_m_additional_beginning_model: Any = None
_m_turn_skip_model: Any = None
_m_rules_one_revealed_card_placement: Any = None
_m_rules_library_selection_capability_shapes: Any = None
_m_rules_qualified_destruction: Any = None
_m_rules_controlled_destruction_source_counters: Any = None
_m_counter_placement_sets: Any = None
_m_counter_placement_targets: Any = None
_m_rules_permanent_resolution_choices: Any = None
_m_event_spell_copy_model: Any = None
_m_declaration_rule_effects: Any = None
_m_rules_detain: Any = None
_m_resolution_characteristic_model: Any = None
_m_rules_resolution_characteristic_shapes: Any = None
_m_rules_loyalty_creature_overwrite: Any = None
_m_rules_other_attacker_token_modes: Any = None
_m_rules_temporary_target_interactions: Any = None
_m_rules_shared_type_library: Any = None
_m_rules_targeted_graveyard_exile: Any = None
_m_rules_all_player_basic_search: Any = None
_m_rules_targeted_search_round: Any = None
_m_rules_targeted_library_exile: Any = None
_m_rules_gravestorm: Any = None
_m_rules_demonstrate: Any = None
_m_rules_ripple: Any = None
_m_rules_paid_alternative_cast_facts: Any = None
_m_rules_colored_hand_reveals: Any = None
_m_rules_named_sacrifice_costs: Any = None
_m_qualified_return_cost_model: Any = None
_m_rules_announced_x_damage_sets: Any = None
_m_rules_library_result_capability_shapes: Any = None
_m_rules_compound_target_sets: Any = None
_m_rules_cast_cascade_grants: Any = None
_m_rules_next_cast_counter_protection: Any = None
_m_rules_next_spell_payment: Any = None
_m_rules_impulse_access_capability_shapes: Any = None
_m_rules_distinct_sacrifices: Any = None
_m_drawing_captured_hand: Any = None
_m_bounded_hand_cast_model: Any = None
_m_dungeon_progress: Any = None
_m_initiative_model: Any = None
_m_rules_manifest_shapes: Any = None
_m_rules_cloak_shapes: Any = None
_m_rules_event_counter_threshold: Any = None
_m_rules_qualified_library_cast: Any = None
_m_rules_target_spell_counter_protection: Any = None
_m_self_zone_move_followups: Any = None
_m_source_self_entry_counter_model: Any = None
_m_rules_revealed_library_top: Any = None
_m_rules_revealed_creature_statistics: Any = None
_m_attachment_destruction_model: Any = None
_m_rules_event_optional_draw_shapes: Any = None
_m_rules_target_all_counter_removal: Any = None
_m_rules_chosen_counter_removal: Any = None
_m_rules_optional_target_results: Any = None
_m_mana_value_filter: Any = None
_m_rules_graveyard_card_targets: Any = None
_m_rules_earthbend_shapes: Any = None
_m_rules_suspect_shapes: Any = None
_m_rules_public_zone_move_capability_shapes: Any = None
_m_public_zone_moves: Any = None
_m_rules_public_exile_result_model: Any = None
_m_counter_permission: Any = None
_m_fixed_keyword_entry_counters: Any = None
_m_zone_trigger_events: Any = None
_m_rules_fixed_dual_damage: Any = None
_m_announced_damage: Any = None
_m_damage_death_exile_model: Any = None
_m_damage_prevention_permission: Any = None
_m_rules_allocated_damage_riders: Any = None
_m_rules_fixed_opponent_land_search: Any = None
_m_rules_colored_permanent_sacrifice: Any = None
_m_rules_created_token_fights: Any = None
_m_rules_apnap_library_reveals: Any = None
_m_rules_repeated_apnap_payment: Any = None
_m_rules_opponent_blight: Any = None
_m_apnap_object_payment: Any = None
_m_rules_opponent_caster_discard_payment: Any = None
_m_library_search_model: Any = None
_m_semantic_runtime_chosen_characteristics: Any = None
_m_reveal_until_library_selection_model: Any = None
_m_variable_library_selection_model: Any = None
_m_fixed_token_production: Any = None
_m_rules_blight_model: Any = None
_m_rules_endure_model: Any = None
_m_library_order_model: Any = None
_m_rules_endure_shapes: Any = None
_m_rules_any_number_target_shapes: Any = None
_m_rules_affected_player_discard_capability_shapes: Any = None
_m_rules_fractional_player_result_shapes: Any = None
_m_rules_nonhand_cast_draw: Any = None
_m_rules_mill_capability_shapes: Any = None
_m_cast_event_amounts: Any = None
_m_query_effect_amount_model: Any = None
_m_reflexive_trigger_model: Any = None
_m_scalar_effect_amount_model: Any = None
_m_activation_paid_characteristic_model: Any = None
_m_rules_token_mill_repeat: Any = None
_m_created_token_counter_model: Any = None
_m_rules_attachment_actions: Any = None
_m_incubate_model: Any = None
_m_rules_token_creation_capability_shapes: Any = None
_m_rules_current_life_effect_amounts: Any = None
_m_rules_turn_life_loss_recovery: Any = None
_m_rules_per_player_query_life: Any = None
_m_rules_per_player_query_damage: Any = None
_m_rules_per_player_life_damage: Any = None
_m_rules_target_player_query_amounts: Any = None
_m_public_alternative_costs: Any = None
_m_rules_conditional_free_cast_shapes: Any = None
_m_rules_announced_x_draw_replacement: Any = None
_m_rules_announced_x_token_threshold: Any = None
_m_rules_optional_draw_discard: Any = None
_m_entry_x_amount_model: Any = None
_m_rules_graveyard_self_return: Any = None
_m_alternative_discard_model: Any = None
_m_discard_result_model: Any = None
_m_rules_untargeted_untap_shapes: Any = None
_m_rules_library_order_shapes: Any = None
_m_public_history_query_model: Any = None
_m_spell_history_ordinal_model: Any = None
_m_rules_x_cost_spell_history: Any = None
_m_rules_modal_node_capabilities: Any = None
_m_pawprint_modes: Any = None
_m_rules_all_kind_counter_shapes: Any = None
_m_rules_counter_target_set_shapes: Any = None
_m_target_count_cost_model: Any = None
_m_target_cardinality: Any = None
_m_static_player_restriction_model: Any = None
_m_life_gain_permission: Any = None
_m_rules_casting_additional_cost_groups: Any = None
_m_fixed_effect_payment: Any = None
_m_resolution_mana_model: Any = None
_m_rules_commander_keyword_grants: Any = None
_m_discover_model: Any = None
_m_library_battlefield_model: Any = None
_m_public_zone_quantity_model: Any = None
_m_prevention_recipient_sets: Any = None
_m_attached_prevention_model: Any = None
_m_attachment_references: Any = None
_m_ability_source_information: Any = None
_m_designation_prevention: Any = None
_m_rules_attacking_token_results: Any = None
_m_rules_created_token_cleanup_shapes: Any = None
_m_source_prevention: Any = None
_m_rules_target_controller_prevention: Any = None
_m_conditional_recipient_model: Any = None
_m_public_zone_condition_model: Any = None
_m_untap_step: Any = None
_m_semantic_runtime_quantified_anthems: Any = None
_m_land_entry_condition_model: Any = None
_m_nonmana_kicker: Any = None
_m_creature_power_damage_model: Any = None
_m_declared_cost_conditions: Any = None
_m_declared_cast_cost_model: Any = None
_m_legend_rule_model: Any = None
_m_public_quantity_mana_model: Any = None


def _load_lazy_zone_and_turn_modules() -> None:
    global _m_rules_airbend
    global _m_rules_graveyard_exile_branches
    global _m_opponent_discard_entry_model
    global _m_rules_graveyard_exile_tokens
    global _m_rules_graveyard_exile_type_outcomes
    global _m_rules_targeted_graveyard_outcomes
    global _m_rules_graveyard_card_results
    global _m_rules_targeted_exile_token_results
    global _m_rules_opponent_exile_draw_results
    global _m_rules_affected_library_search_batch
    global _m_rules_land_play_permissions
    global _m_rules_library_top_turn_life_play
    global _m_rules_temporary_cast_timing
    global _m_regeneration
    global _m_rules_destruction_result_model
    global _m_rules_delayed_land_untap
    global _m_rules_main_phase_combats
    global _m_rules_exile_count_reveal
    global _m_extra_combat_model
    global _m_additional_beginning_model
    global _m_turn_skip_model
    global _m_rules_one_revealed_card_placement
    global _m_rules_library_selection_capability_shapes
    global _m_rules_qualified_destruction
    global _m_rules_controlled_destruction_source_counters
    global _m_counter_placement_sets
    global _m_counter_placement_targets
    global _m_rules_permanent_resolution_choices
    global _m_event_spell_copy_model
    global _m_declaration_rule_effects
    global _m_rules_detain
    global _m_resolution_characteristic_model
    global _m_rules_resolution_characteristic_shapes
    global _m_rules_loyalty_creature_overwrite
    global _m_rules_other_attacker_token_modes
    global _m_rules_temporary_target_interactions
    global _m_rules_shared_type_library
    global _m_rules_targeted_graveyard_exile
    global _m_rules_all_player_basic_search
    global _m_rules_targeted_search_round
    global _m_rules_targeted_library_exile
    global _m_rules_gravestorm
    global _m_rules_demonstrate
    global _m_rules_ripple
    from ..rules import airbend as _m_rules_airbend
    from ..rules import graveyard_exile_branches as _m_rules_graveyard_exile_branches
    from .. import opponent_discard_entry_model as _m_opponent_discard_entry_model
    from ..rules import graveyard_exile_tokens as _m_rules_graveyard_exile_tokens
    from ..rules import graveyard_exile_type_outcomes as _m_rules_graveyard_exile_type_outcomes
    from ..rules import targeted_graveyard_outcomes as _m_rules_targeted_graveyard_outcomes
    from ..rules import graveyard_card_results as _m_rules_graveyard_card_results
    from ..rules import targeted_exile_token_results as _m_rules_targeted_exile_token_results
    from ..rules import opponent_exile_draw_results as _m_rules_opponent_exile_draw_results
    from ..rules import affected_library_search_batch as _m_rules_affected_library_search_batch
    from ..rules import land_play_permissions as _m_rules_land_play_permissions
    from ..rules import library_top_turn_life_play as _m_rules_library_top_turn_life_play
    from ..rules import temporary_cast_timing as _m_rules_temporary_cast_timing
    from .. import regeneration as _m_regeneration
    from ..rules import destruction_result_model as _m_rules_destruction_result_model
    from ..rules import delayed_land_untap as _m_rules_delayed_land_untap
    from ..rules import main_phase_combats as _m_rules_main_phase_combats
    from ..rules import exile_count_reveal as _m_rules_exile_count_reveal
    from .. import extra_combat_model as _m_extra_combat_model
    from .. import additional_beginning_model as _m_additional_beginning_model
    from .. import turn_skip_model as _m_turn_skip_model
    from ..rules import one_revealed_card_placement as _m_rules_one_revealed_card_placement
    from ..rules import library_selection_capability_shapes as _m_rules_library_selection_capability_shapes
    from ..rules import qualified_destruction as _m_rules_qualified_destruction
    from ..rules import controlled_destruction_source_counters as _m_rules_controlled_destruction_source_counters
    from .. import counter_placement_sets as _m_counter_placement_sets
    from .. import counter_placement_targets as _m_counter_placement_targets
    from ..rules import permanent_resolution_choices as _m_rules_permanent_resolution_choices
    from .. import event_spell_copy_model as _m_event_spell_copy_model
    from .. import declaration_rule_effects as _m_declaration_rule_effects
    from ..rules import detain as _m_rules_detain
    from .. import resolution_characteristic_model as _m_resolution_characteristic_model
    from ..rules import resolution_characteristic_shapes as _m_rules_resolution_characteristic_shapes
    from ..rules import loyalty_creature_overwrite as _m_rules_loyalty_creature_overwrite
    from ..rules import other_attacker_token_modes as _m_rules_other_attacker_token_modes
    from ..rules import temporary_target_interactions as _m_rules_temporary_target_interactions
    from ..rules import shared_type_library as _m_rules_shared_type_library
    from ..rules import targeted_graveyard_exile as _m_rules_targeted_graveyard_exile
    from ..rules import all_player_basic_search as _m_rules_all_player_basic_search
    from ..rules import targeted_search_round as _m_rules_targeted_search_round
    from ..rules import targeted_library_exile as _m_rules_targeted_library_exile
    from ..rules import gravestorm as _m_rules_gravestorm
    from ..rules import demonstrate as _m_rules_demonstrate
    from ..rules import ripple as _m_rules_ripple


def _load_lazy_casting_and_library_modules() -> None:
    global _m_rules_paid_alternative_cast_facts
    global _m_rules_colored_hand_reveals
    global _m_rules_named_sacrifice_costs
    global _m_qualified_return_cost_model
    global _m_rules_announced_x_damage_sets
    global _m_rules_library_result_capability_shapes
    global _m_rules_compound_target_sets
    global _m_rules_cast_cascade_grants
    global _m_rules_next_cast_counter_protection
    global _m_rules_next_spell_payment
    global _m_rules_impulse_access_capability_shapes
    global _m_rules_distinct_sacrifices
    global _m_drawing_captured_hand
    global _m_bounded_hand_cast_model
    global _m_dungeon_progress
    global _m_initiative_model
    global _m_rules_manifest_shapes
    global _m_rules_cloak_shapes
    global _m_rules_event_counter_threshold
    global _m_rules_qualified_library_cast
    global _m_rules_target_spell_counter_protection
    global _m_self_zone_move_followups
    global _m_source_self_entry_counter_model
    global _m_rules_revealed_library_top
    global _m_rules_revealed_creature_statistics
    global _m_attachment_destruction_model
    global _m_rules_event_optional_draw_shapes
    global _m_rules_target_all_counter_removal
    global _m_rules_chosen_counter_removal
    global _m_rules_optional_target_results
    global _m_mana_value_filter
    global _m_rules_graveyard_card_targets
    global _m_rules_earthbend_shapes
    global _m_rules_suspect_shapes
    global _m_rules_public_zone_move_capability_shapes
    global _m_public_zone_moves
    global _m_rules_public_exile_result_model
    global _m_counter_permission
    global _m_fixed_keyword_entry_counters
    global _m_zone_trigger_events
    global _m_rules_fixed_dual_damage
    global _m_announced_damage
    global _m_damage_death_exile_model
    global _m_damage_prevention_permission
    from ..rules import paid_alternative_cast_facts as _m_rules_paid_alternative_cast_facts
    from ..rules import colored_hand_reveals as _m_rules_colored_hand_reveals
    from ..rules import named_sacrifice_costs as _m_rules_named_sacrifice_costs
    from .. import qualified_return_cost_model as _m_qualified_return_cost_model
    from ..rules import announced_x_damage_sets as _m_rules_announced_x_damage_sets
    from ..rules import library_result_capability_shapes as _m_rules_library_result_capability_shapes
    from ..rules import compound_target_sets as _m_rules_compound_target_sets
    from ..rules import cast_cascade_grants as _m_rules_cast_cascade_grants
    from ..rules import next_cast_counter_protection as _m_rules_next_cast_counter_protection
    from ..rules import next_spell_payment as _m_rules_next_spell_payment
    from ..rules import impulse_access_capability_shapes as _m_rules_impulse_access_capability_shapes
    from ..rules import distinct_sacrifices as _m_rules_distinct_sacrifices
    from ..drawing import captured_hand as _m_drawing_captured_hand
    from .. import bounded_hand_cast_model as _m_bounded_hand_cast_model
    from .. import dungeon_progress as _m_dungeon_progress
    from .. import initiative_model as _m_initiative_model
    from ..rules import manifest_shapes as _m_rules_manifest_shapes
    from ..rules import cloak_shapes as _m_rules_cloak_shapes
    from ..rules import event_counter_threshold as _m_rules_event_counter_threshold
    from ..rules import qualified_library_cast as _m_rules_qualified_library_cast
    from ..rules import target_spell_counter_protection as _m_rules_target_spell_counter_protection
    from .. import self_zone_move_followups as _m_self_zone_move_followups
    from .. import source_self_entry_counter_model as _m_source_self_entry_counter_model
    from ..rules import revealed_library_top as _m_rules_revealed_library_top
    from ..rules import revealed_creature_statistics as _m_rules_revealed_creature_statistics
    from .. import attachment_destruction_model as _m_attachment_destruction_model
    from ..rules import event_optional_draw_shapes as _m_rules_event_optional_draw_shapes
    from ..rules import target_all_counter_removal as _m_rules_target_all_counter_removal
    from ..rules import chosen_counter_removal as _m_rules_chosen_counter_removal
    from ..rules import optional_target_results as _m_rules_optional_target_results
    from .. import mana_value_filter as _m_mana_value_filter
    from ..rules import graveyard_card_targets as _m_rules_graveyard_card_targets
    from ..rules import earthbend_shapes as _m_rules_earthbend_shapes
    from ..rules import suspect_shapes as _m_rules_suspect_shapes
    from ..rules import public_zone_move_capability_shapes as _m_rules_public_zone_move_capability_shapes
    from .. import public_zone_moves as _m_public_zone_moves
    from ..rules import public_exile_result_model as _m_rules_public_exile_result_model
    from .. import counter_permission as _m_counter_permission
    from .. import fixed_keyword_entry_counters as _m_fixed_keyword_entry_counters
    from .. import zone_trigger_events as _m_zone_trigger_events
    from ..rules import fixed_dual_damage as _m_rules_fixed_dual_damage
    from .. import announced_damage as _m_announced_damage
    from .. import damage_death_exile_model as _m_damage_death_exile_model
    from .. import damage_prevention_permission as _m_damage_prevention_permission


def _load_lazy_damage_and_token_modules() -> None:
    global _m_rules_allocated_damage_riders
    global _m_rules_fixed_opponent_land_search
    global _m_rules_colored_permanent_sacrifice
    global _m_rules_created_token_fights
    global _m_rules_apnap_library_reveals
    global _m_rules_repeated_apnap_payment
    global _m_rules_opponent_blight
    global _m_apnap_object_payment
    global _m_rules_opponent_caster_discard_payment
    global _m_library_search_model
    global _m_semantic_runtime_chosen_characteristics
    global _m_reveal_until_library_selection_model
    global _m_variable_library_selection_model
    global _m_fixed_token_production
    global _m_rules_blight_model
    global _m_rules_endure_model
    global _m_library_order_model
    global _m_rules_endure_shapes
    global _m_rules_any_number_target_shapes
    global _m_rules_affected_player_discard_capability_shapes
    global _m_rules_fractional_player_result_shapes
    global _m_rules_nonhand_cast_draw
    global _m_rules_mill_capability_shapes
    global _m_cast_event_amounts
    global _m_query_effect_amount_model
    global _m_reflexive_trigger_model
    global _m_scalar_effect_amount_model
    global _m_activation_paid_characteristic_model
    global _m_rules_token_mill_repeat
    global _m_created_token_counter_model
    global _m_rules_attachment_actions
    global _m_incubate_model
    global _m_rules_token_creation_capability_shapes
    global _m_rules_current_life_effect_amounts
    global _m_rules_turn_life_loss_recovery
    global _m_rules_per_player_query_life
    global _m_rules_per_player_query_damage
    global _m_rules_per_player_life_damage
    global _m_rules_target_player_query_amounts
    global _m_public_alternative_costs
    global _m_rules_conditional_free_cast_shapes
    global _m_rules_announced_x_draw_replacement
    global _m_rules_announced_x_token_threshold
    global _m_rules_optional_draw_discard
    from ..rules import allocated_damage_riders as _m_rules_allocated_damage_riders
    from ..rules import fixed_opponent_land_search as _m_rules_fixed_opponent_land_search
    from ..rules import colored_permanent_sacrifice as _m_rules_colored_permanent_sacrifice
    from ..rules import created_token_fights as _m_rules_created_token_fights
    from ..rules import apnap_library_reveals as _m_rules_apnap_library_reveals
    from ..rules import repeated_apnap_payment as _m_rules_repeated_apnap_payment
    from ..rules import opponent_blight as _m_rules_opponent_blight
    from .. import apnap_object_payment as _m_apnap_object_payment
    from ..rules import opponent_caster_discard_payment as _m_rules_opponent_caster_discard_payment
    from .. import library_search_model as _m_library_search_model
    from ..semantic_runtime import chosen_characteristics as _m_semantic_runtime_chosen_characteristics
    from .. import reveal_until_library_selection_model as _m_reveal_until_library_selection_model
    from .. import variable_library_selection_model as _m_variable_library_selection_model
    from .. import fixed_token_production as _m_fixed_token_production
    from ..rules import blight_model as _m_rules_blight_model
    from ..rules import endure_model as _m_rules_endure_model
    from .. import library_order_model as _m_library_order_model
    from ..rules import endure_shapes as _m_rules_endure_shapes
    from ..rules import any_number_target_shapes as _m_rules_any_number_target_shapes
    from ..rules import affected_player_discard_capability_shapes as _m_rules_affected_player_discard_capability_shapes
    from ..rules import fractional_player_result_shapes as _m_rules_fractional_player_result_shapes
    from ..rules import nonhand_cast_draw as _m_rules_nonhand_cast_draw
    from ..rules import mill_capability_shapes as _m_rules_mill_capability_shapes
    from .. import cast_event_amounts as _m_cast_event_amounts
    from .. import query_effect_amount_model as _m_query_effect_amount_model
    from .. import reflexive_trigger_model as _m_reflexive_trigger_model
    from .. import scalar_effect_amount_model as _m_scalar_effect_amount_model
    from .. import activation_paid_characteristic_model as _m_activation_paid_characteristic_model
    from ..rules import token_mill_repeat as _m_rules_token_mill_repeat
    from .. import created_token_counter_model as _m_created_token_counter_model
    from ..rules import attachment_actions as _m_rules_attachment_actions
    from .. import incubate_model as _m_incubate_model
    from ..rules import token_creation_capability_shapes as _m_rules_token_creation_capability_shapes
    from ..rules import current_life_effect_amounts as _m_rules_current_life_effect_amounts
    from ..rules import turn_life_loss_recovery as _m_rules_turn_life_loss_recovery
    from ..rules import per_player_query_life as _m_rules_per_player_query_life
    from ..rules import per_player_query_damage as _m_rules_per_player_query_damage
    from ..rules import per_player_life_damage as _m_rules_per_player_life_damage
    from ..rules import target_player_query_amounts as _m_rules_target_player_query_amounts
    from .. import public_alternative_costs as _m_public_alternative_costs
    from ..rules import conditional_free_cast_shapes as _m_rules_conditional_free_cast_shapes
    from ..rules import announced_x_draw_replacement as _m_rules_announced_x_draw_replacement
    from ..rules import announced_x_token_threshold as _m_rules_announced_x_token_threshold
    from ..rules import optional_draw_discard as _m_rules_optional_draw_discard


def _load_lazy_cost_and_prevention_modules() -> None:
    global _m_entry_x_amount_model
    global _m_rules_graveyard_self_return
    global _m_alternative_discard_model
    global _m_discard_result_model
    global _m_rules_untargeted_untap_shapes
    global _m_rules_library_order_shapes
    global _m_public_history_query_model
    global _m_spell_history_ordinal_model
    global _m_rules_x_cost_spell_history
    global _m_rules_modal_node_capabilities
    global _m_pawprint_modes
    global _m_rules_all_kind_counter_shapes
    global _m_rules_counter_target_set_shapes
    global _m_target_count_cost_model
    global _m_target_cardinality
    global _m_static_player_restriction_model
    global _m_life_gain_permission
    global _m_rules_casting_additional_cost_groups
    global _m_fixed_effect_payment
    global _m_resolution_mana_model
    global _m_rules_commander_keyword_grants
    global _m_discover_model
    global _m_library_battlefield_model
    global _m_public_zone_quantity_model
    global _m_prevention_recipient_sets
    global _m_attached_prevention_model
    global _m_attachment_references
    global _m_ability_source_information
    global _m_designation_prevention
    global _m_rules_attacking_token_results
    global _m_rules_created_token_cleanup_shapes
    global _m_source_prevention
    global _m_rules_target_controller_prevention
    global _m_conditional_recipient_model
    global _m_public_zone_condition_model
    global _m_untap_step
    global _m_semantic_runtime_quantified_anthems
    global _m_land_entry_condition_model
    global _m_nonmana_kicker
    global _m_creature_power_damage_model
    global _m_declared_cost_conditions
    global _m_declared_cast_cost_model
    global _m_legend_rule_model
    global _m_public_quantity_mana_model
    from .. import entry_x_amount_model as _m_entry_x_amount_model
    from ..rules import graveyard_self_return as _m_rules_graveyard_self_return
    from .. import alternative_discard_model as _m_alternative_discard_model
    from .. import discard_result_model as _m_discard_result_model
    from ..rules import untargeted_untap_shapes as _m_rules_untargeted_untap_shapes
    from ..rules import library_order_shapes as _m_rules_library_order_shapes
    from .. import public_history_query_model as _m_public_history_query_model
    from .. import spell_history_ordinal_model as _m_spell_history_ordinal_model
    from ..rules import x_cost_spell_history as _m_rules_x_cost_spell_history
    from ..rules import modal_node_capabilities as _m_rules_modal_node_capabilities
    from .. import pawprint_modes as _m_pawprint_modes
    from ..rules import all_kind_counter_shapes as _m_rules_all_kind_counter_shapes
    from ..rules import counter_target_set_shapes as _m_rules_counter_target_set_shapes
    from .. import target_count_cost_model as _m_target_count_cost_model
    from .. import target_cardinality as _m_target_cardinality
    from .. import static_player_restriction_model as _m_static_player_restriction_model
    from .. import life_gain_permission as _m_life_gain_permission
    from ..rules import casting_additional_cost_groups as _m_rules_casting_additional_cost_groups
    from .. import fixed_effect_payment as _m_fixed_effect_payment
    from .. import resolution_mana_model as _m_resolution_mana_model
    from ..rules import commander_keyword_grants as _m_rules_commander_keyword_grants
    from .. import discover_model as _m_discover_model
    from .. import library_battlefield_model as _m_library_battlefield_model
    from .. import public_zone_quantity_model as _m_public_zone_quantity_model
    from .. import prevention_recipient_sets as _m_prevention_recipient_sets
    from .. import attached_prevention_model as _m_attached_prevention_model
    from .. import attachment_references as _m_attachment_references
    from .. import ability_source_information as _m_ability_source_information
    from .. import designation_prevention as _m_designation_prevention
    from ..rules import attacking_token_results as _m_rules_attacking_token_results
    from ..rules import created_token_cleanup_shapes as _m_rules_created_token_cleanup_shapes
    from .. import source_prevention as _m_source_prevention
    from ..rules import target_controller_prevention as _m_rules_target_controller_prevention
    from .. import conditional_recipient_model as _m_conditional_recipient_model
    from .. import public_zone_condition_model as _m_public_zone_condition_model
    from .. import untap_step as _m_untap_step
    from ..semantic_runtime import quantified_anthems as _m_semantic_runtime_quantified_anthems
    from .. import land_entry_condition_model as _m_land_entry_condition_model
    from .. import nonmana_kicker as _m_nonmana_kicker
    from .. import creature_power_damage_model as _m_creature_power_damage_model
    from .. import declared_cost_conditions as _m_declared_cost_conditions
    from .. import declared_cast_cost_model as _m_declared_cast_cost_model
    from .. import legend_rule_model as _m_legend_rule_model
    from .. import public_quantity_mana_model as _m_public_quantity_mana_model


def _load_lazy_modules() -> None:
    global _MODS_LOADED
    if _MODS_LOADED:
        return
    _load_lazy_zone_and_turn_modules()
    _load_lazy_casting_and_library_modules()
    _load_lazy_damage_and_token_modules()
    _load_lazy_cost_and_prevention_modules()
    _MODS_LOADED = True

def _movement_result_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()

    from ..rules.creature_parity_exile import payload_dependencies as parity_exile_dependencies
    if required := parity_exile_dependencies(value):
        return required
    if value.get("handler_id") == _m_opponent_discard_entry_model.OPPONENT_DISCARD_ENTRY_HANDLER:
        return _m_opponent_discard_entry_model.OpponentDiscardEntrySpec.from_descriptor(value).dependencies

    return (_m_rules_airbend.airbend_effect_payload_dependencies(value)
        or _m_rules_graveyard_exile_branches.graveyard_exile_branch_payload_dependencies(value)
        or _m_rules_graveyard_exile_tokens.graveyard_exile_token_payload_dependencies(value)
        or _m_rules_graveyard_exile_type_outcomes.graveyard_exile_type_outcome_payload_dependencies(value)
        or _m_rules_targeted_graveyard_outcomes.targeted_graveyard_outcome_payload_dependencies(value)
        or _m_rules_graveyard_card_results.graveyard_card_counter_life_payload_dependencies(value)
        or _m_rules_targeted_exile_token_results.targeted_exile_token_payload_dependencies(value)
        or _m_rules_opponent_exile_draw_results.opponent_exile_draw_payload_dependencies(value)
        or _m_rules_affected_library_search_batch.exile_land_payload_dependencies(value))


def _temporary_play_permission_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()

    if _m_rules_library_top_turn_life_play.LIBRARY_TOP_LIFE_PLAY_TURN_FIELD in value:
        _m_rules_library_top_turn_life_play.validate_library_top_life_play_turn_effect(value)
        return _m_rules_library_top_turn_life_play.LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES
    if _m_rules_land_play_permissions.TURN_LAND_PLAY_ALLOWANCE_FIELD in value:
        _m_rules_land_play_permissions.turn_land_plays_effect_amount(value)
        return (_m_rules_land_play_permissions.TURN_LAND_PLAY_ALLOWANCE_CAPABILITY,)
    if _m_rules_temporary_cast_timing.TEMPORARY_CAST_TIMING_FIELD in value:
        return _m_rules_temporary_cast_timing.temporary_cast_timing_payload_dependencies(value)
    return ()


def _destruction_regeneration_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Read typed regeneration or destruction before ordinary operations."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    if _m_regeneration.is_controlled_creature_regeneration(value):
        return _m_regeneration.controlled_creature_regeneration_dependencies(value)
    if _m_rules_destruction_result_model.CREATURE_TYPE_DESTRUCTION_FIELD in value:
        _m_rules_destruction_result_model.ChosenCreatureTypeDestruction.from_effect(value)
        return _m_rules_destruction_result_model.CREATURE_TYPE_DESTRUCTION_DEPENDENCIES
    if _m_rules_destruction_result_model.NEXT_END_STEP_DESTRUCTION_FIELD in value:
        _m_rules_destruction_result_model.validate_next_end_step_destruction(value)
        return _m_rules_destruction_result_model.NEXT_END_STEP_DESTRUCTION_DEPENDENCIES
    return ()


def _turn_phase_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate instructions that schedule or skip ordinary turn boundaries."""
    if not _MODS_LOADED:
        _load_lazy_modules()

    if _m_rules_exile_count_reveal.IMMEDIATE_FIELD in value:
        return _m_rules_exile_count_reveal.immediate_payload_dependencies(value)
    if _m_rules_exile_count_reveal.FIELD in value:
        if value != _m_rules_exile_count_reveal.EFFECT:
            raise ValueError("Only the original exile instruction may schedule a counted reveal")
        return _m_rules_exile_count_reveal.DEPS
    if _m_rules_delayed_land_untap.FIELD in value:
        _m_rules_delayed_land_untap.validate_next_end_step_land_untap(value)
        return (_m_rules_delayed_land_untap.CAPABILITY,)
    if combats := _m_rules_main_phase_combats.main_phase_combat_payload_dependencies(value):
        return combats
    if _m_extra_combat_model.EXTRA_COMBAT_FOLLOWUP_FIELD in value:
        return _m_extra_combat_model.extra_combat_effect_capabilities(value)
    if value.get("op") == _m_additional_beginning_model.ADDITIONAL_BEGINNING_OPERATION:
        _m_additional_beginning_model.decode_additional_beginning_instruction(value)
        return (_m_additional_beginning_model.ADDITIONAL_BEGINNING_CAPABILITY,)
    if value.get("op") == "schedule_turn_skip":
        _m_turn_skip_model.decode_turn_skip_instruction(value)
        return (_m_turn_skip_model.TURN_SKIP_CAPABILITY,)
    return ()


def _library_placement_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate the closed fixed-library placement instruction family."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    if value.get("op") == _m_rules_one_revealed_card_placement.REVEAL_ONE_TOP_OPERATION:
        return _m_rules_one_revealed_card_placement.OneRevealedCardPlacement.from_effect(value).capabilities
    if value.get("op") in {_m_rules_one_revealed_card_placement.PLACE_REVEALED_TOP_OPERATION, _m_rules_one_revealed_card_placement.ENTER_REVEALED_TOP_OPERATION}:
        raise ValueError("Top-card placement requires the committed reveal result")
    if value.get('op') == 'fixed_library_selection':
        owners = _m_rules_library_selection_capability_shapes.fixed_library_selection_node_capabilities(effects=(value,), target_schema=None, mechanic_ids=('fixed-library-selection',))
        if not owners:raise ValueError('Fixed library selection requires its complete owned descriptor')
        return owners
    return ()


def _destruction_payload_dependencies(value):
    if not _MODS_LOADED:
        _load_lazy_modules()

    if _m_rules_controlled_destruction_source_counters.uses_controlled_destruction_source_counters(value):
        return _m_rules_controlled_destruction_source_counters.controlled_destruction_source_counter_dependencies(value)
    return _m_rules_qualified_destruction.qualified_destruction_payload_dependencies(value)


def _counter_recipient_choice_and_set_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()

    return (_m_counter_placement_targets.controlled_creature_counter_choice_dependencies(value)
            or _m_rules_permanent_resolution_choices.controlled_creature_protection_dependencies(value)
            or _m_counter_placement_sets.controlled_nonflying_counter_payload_dependencies(value))


def _delayed_cast_payload_dependencies(value):
    if not _MODS_LOADED:
        _load_lazy_modules()
    if _m_event_spell_copy_model.NEXT_CAST_COPY_FIELD in value:
        return _m_event_spell_copy_model.next_cast_copy_payload(value).capability_dependencies
    if _m_event_spell_copy_model.SAME_TURN_CAST_KEYWORD_FIELD in value:
        _m_event_spell_copy_model.validate_same_turn_cast_keyword_effect(value)
        return _m_event_spell_copy_model.SAME_TURN_CAST_KEYWORD_REQUIRED
    if _m_event_spell_copy_model.SAME_TURN_CAST_COUNTER_FIELD in value:
        _m_event_spell_copy_model.validate_same_turn_cast_counter_effect(value)
        return _m_event_spell_copy_model.SAME_TURN_CAST_COUNTER_REQUIRED
    return ()


def _permanent_restriction_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()

    if _m_declaration_rule_effects.TARGET_TAP_ACTIVATION_LOCK_FIELD in value:
        return _m_declaration_rule_effects.target_tap_activation_lock_dependencies(value)
    if value.get("op") == "detain_permanents":
        _m_rules_detain.validate_detain_instruction(value)
        return (_m_rules_detain.DETAIN_CAPABILITY,)
    if value.get("op") == "restrict_permanent_actions_until_next_turn":
        _m_rules_detain.validate_direct_action_prohibition(value)
        return (_m_rules_detain.DIRECT_PROHIBITION_CAPABILITY,)
    return ()


def _fixed_characteristic_payload_dependencies(value, version):
    if not _MODS_LOADED:
        _load_lazy_modules()
    if value.get("op") != CHARACTERISTIC_OPERATION:
        return ()
    if type(version) is int and version == _m_resolution_characteristic_model.ALL_CREATURE_ABILITY_LOSS_VERSION:

        owners = _m_rules_resolution_characteristic_shapes.fixed_resolution_characteristic_capabilities(
            effects=(value,), target_schema=None,
            mechanic_ids=(_m_resolution_characteristic_model.PERMANENT_CHARACTERISTIC_MECHANIC, "cr-611-continuous-effects"),
        )
        if not owners:
            raise ValueError("Ability loss requires the exact public creature-set instruction")
        return owners
    if version == _m_resolution_characteristic_model.INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION:

        fixed_resolution_characteristic_instruction(value)
        return _m_rules_loyalty_creature_overwrite.DEPENDENCIES
    if (type(version) is int
            and version in INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS | {
                *TARGET_CARD_TYPE_ADDITION_VERSIONS, INDEFINITE_TARGET_LAND_ANIMATION_VERSION,
                GRANTED_LAND_ANIMATION_VERSION, _m_resolution_characteristic_model.GRANTED_MATCH_PROTECTION_VERSION,
            }):
        spec, _selection = fixed_resolution_characteristic_instruction(value)
        return spec.capability_dependencies
    if version == DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION:
        fixed_resolution_characteristic_instruction(value)
        return (DERIVED_CHARACTERISTIC_CAPABILITY,)
    return ()


def _owned_operation_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate the closed payloads of independently owned instructions."""
    if not _MODS_LOADED:
        _load_lazy_modules()

    if tokens := _m_rules_other_attacker_token_modes.other_attacker_token_payload_dependencies(value):
        return tokens
    if counters := _counter_recipient_choice_and_set_dependencies(value):
        return counters
    if land_count := _m_rules_temporary_target_interactions.land_count_sign_payload_dependencies(value):
        return land_count
    if destruction_choice := _m_rules_permanent_resolution_choices.permanent_type_destruction_payload_dependencies(value):
        return destruction_choice
    if movement_result := _movement_result_payload_dependencies(value):return movement_result
    if shared_type := _m_rules_shared_type_library.shared_type_library_payload_dependencies(value):
        return shared_type
    if graveyard_choice := _m_rules_targeted_graveyard_exile.targeted_graveyard_exile_payload_dependencies(value):return graveyard_choice
    if _m_rules_all_player_basic_search.FIELD in value:
        return _m_rules_all_player_basic_search.payload_dependencies(value)
    if target_round := _m_rules_targeted_search_round.targeted_search_round_payload_dependencies(value):return target_round
    if targeted_search := _m_rules_targeted_library_exile.targeted_library_exile_payload_dependencies(value):return targeted_search
    if gravestorm := _m_rules_gravestorm.gravestorm_payload_dependencies(value):return gravestorm
    if demonstrate := _m_rules_demonstrate.demonstrate_payload_dependencies(value):return demonstrate
    if ripple := _m_rules_ripple.ripple_payload_dependencies(value):return ripple
    if paid_alternative := _m_rules_paid_alternative_cast_facts.paid_alternative_payload_dependencies(value):return paid_alternative
    if reveal := _m_rules_colored_hand_reveals.colored_hand_reveal_payload_dependencies(value):return reveal
    if qualified_price := _m_rules_named_sacrifice_costs.qualified_sacrifice_payload_dependencies(value):return qualified_price
    if price := _m_qualified_return_cost_model.qualified_return_cost_payload_dependencies(value):return price
    if damage_set := _m_rules_announced_x_damage_sets.announced_x_damage_set_dependencies(value):return damage_set
    if library_required := _m_rules_library_result_capability_shapes.library_result_payload_dependencies(value):
        return library_required
    if value.get('selection_kind') == 'attached_permanent_destruction':
        _m_attachment_destruction_model.AttachmentDestructionSetSpec.from_dict(value)
        return (_m_attachment_destruction_model.ATTACHED_DESTRUCTION_CAPABILITY,)
    if 'event_optional_draw_version' in value:
        return _m_rules_event_optional_draw_shapes.validate_event_optional_draw_payload(value)
    if value.get('op') == 'remove_all_counters' and value.get('schema_version') == 3:
        return _m_rules_target_all_counter_removal.named_target_all_counter_payload_dependencies(value)
    if value.get('op') == 'remove_chosen_counter':
        return _m_rules_chosen_counter_removal.chosen_counter_removal_payload_dependencies(value)
    if 'optional_target_result' in value:
        return _m_rules_optional_target_results.optional_target_result_payload_dependencies(value)
    if compound := _m_rules_compound_target_sets.compound_target_payload_dependencies(value):return compound
    if placement := _library_placement_payload_dependencies(value):
        return placement
    if 'mana_value_filter' in value:
        return _m_mana_value_filter.ManaValueFilter.from_dict(value['mana_value_filter']).capability_dependencies
    if impulse := _m_rules_impulse_access_capability_shapes.declared_impulse_access_dependencies(value) or _m_rules_impulse_access_capability_shapes.next_end_step_impulse_dependencies(value):
        return impulse
    if "entry_clash" in value:
        from ..rules.clash import ENTRY_CLASH_CAPABILITY, validate_entry_clash
        validate_entry_clash(value)
        return (ENTRY_CLASH_CAPABILITY,)
    if "defender_clash" in value:
        from ..rules.clash import CLASH_CAPABILITY, validate_defender_clash
        validate_defender_clash(value)
        return (CLASH_CAPABILITY,)
    if owned_choice := (_m_bounded_hand_cast_model.bounded_hand_cast_payload_dependencies(value)
                        or _m_rules_distinct_sacrifices.distinct_sacrifice_payload_dependencies(value) or _m_drawing_captured_hand.captured_draw_cast_payload_dependencies(value)
                        or _m_dungeon_progress.venture_payload_dependencies(value) or _m_initiative_model.initiative_payload_dependencies(value)
                        or _m_rules_manifest_shapes.manifest_result_payload_dependencies(value) or _m_rules_cloak_shapes.cloak_payload_dependencies(value)
                        or _m_rules_event_counter_threshold.event_counter_threshold_payload_dependencies(value)
                        or _m_rules_qualified_library_cast.qualified_library_cast_payload_dependencies(value)):
        return owned_choice
    if CHOSEN_IMPULSE_GRANT_FIELD in value:
        raise ValueError("Chosen impulse grants are produced only by an authoritative exile choice")
    if permission := _temporary_play_permission_payload_dependencies(value):
        return permission
    if delayed_cast := _delayed_cast_payload_dependencies(value):
        return delayed_cast
    if _m_rules_next_cast_counter_protection.is_versioned_next_cast_protection(value):
        return _m_rules_next_cast_counter_protection.next_cast_protection_payload_dependencies(value)
    if _m_rules_target_spell_counter_protection.is_target_spell_counter_protection_effect(value):
        return _m_rules_target_spell_counter_protection.target_spell_counter_protection_payload_dependencies(value)
    if value.get("op") == _m_rules_cast_cascade_grants.CAST_CASCADE_OPERATION:
        return _m_rules_cast_cascade_grants.cast_cascade_payload_dependencies(value)
    if value.get("op") == _m_rules_next_spell_payment.NEXT_SPELL_PAYMENT_OPERATION:
        return _m_rules_next_spell_payment.next_spell_payment_payload_dependencies(value)
    version = value.get("schema_version")
    if value.get("op") == "return_graveyard_card_to_owner_hand":

        return _m_rules_graveyard_card_targets.public_graveyard_return_payload_dependencies(value)
    if characteristics := _fixed_characteristic_payload_dependencies(value, version):
        return characteristics
    if restriction := _permanent_restriction_payload_dependencies(value):
        return restriction
    if owned := _m_source_self_entry_counter_model.source_self_entry_counter_payload_dependencies(value):return owned
    if owned := _m_self_zone_move_followups.self_entry_followup_payload_dependencies(value):return owned
    if phase := _turn_phase_payload_dependencies(value):
        return phase
    if value.get("op") in ("earthbend_land", "finish_earthbend_land", "return_earthbent_objects"):
        return _m_rules_earthbend_shapes.earthbend_descriptor_dependencies(value)
    if value.get("op") in {SUSPECT_OPERATION, HARNESS_OPERATION}:
        return _m_rules_suspect_shapes.designation_descriptor_dependencies(value)
    destruction = _destruction_payload_dependencies(value)
    if value.get("op") == "destroy_all" and "followup" in value:

        return (*destruction, *_m_rules_destruction_result_model.DestructionFollowup.from_destruction_effect(value).capability_dependencies)
    if destruction:
        return destruction
    if value.get("op") == "move_public_zone_set":

        dependencies = _m_rules_public_zone_move_capability_shapes.public_zone_move_set_runtime_dependencies(value)
        if "followup" not in value:
            return dependencies

        followup = _m_rules_public_exile_result_model.PublicExileFollowup.from_dict(value["followup"])
        followup.validate_move(_m_public_zone_moves.PublicZoneMoveSetSpec.from_dict(value["set"]))
        return (*dependencies, *followup.capability_dependencies)
    if value.get("op") == _m_rules_revealed_library_top.REVEAL_TOP_OPERATION:
        return _m_rules_revealed_library_top.RevealedLibraryTopSpec.from_effect(value).capability_dependencies
    if value.get("op") == _m_rules_revealed_creature_statistics.REVEALED_CREATURE_OPERATION:
        return _m_rules_revealed_creature_statistics.revealed_creature_dependencies(value)
    return ()


def _counter_payload_dependencies(value: Mapping[str, Any], mechanics: tuple[str, ...]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()

    if _m_counter_placement_sets.PAIRED_PLANESWALKER_LOYALTY_FIELD in value:
        return _m_counter_placement_sets.paired_planeswalker_loyalty_dependencies(value)
    if value.get("kind") == _m_fixed_keyword_entry_counters.FIXED_KEYWORD_ENTRY_FRAGMENT:
        _m_fixed_keyword_entry_counters.FixedKeywordEntryCounterSpec.from_dict(value.get("value"))
        return (_m_fixed_keyword_entry_counters.FIXED_KEYWORD_ENTRY_CAPABILITY,)
    return (
        *_m_counter_permission.counter_prohibition_payload_dependencies(value, coverage=mechanics),
        *_m_zone_trigger_events.counter_destination_payload_dependencies(value),
    )


def _damage_payload_dependencies(value, mechanics):
    if not _MODS_LOADED:
        _load_lazy_modules()
    if 'fixed_target_controller_damage' in value:
        return _m_rules_fixed_dual_damage.fixed_dual_damage_payload_dependencies(value,mechanics=mechanics)

    if _m_announced_damage.ANNOUNCED_DAMAGE_EFFECT_FIELD in value:
        spec = _m_announced_damage.validate_announced_damage_effect(value)

        normal = spec.capability_dependencies if isinstance(spec, _m_announced_damage.VariableDamageAllocationSpec) else (_m_announced_damage.ANNOUNCED_DAMAGE_CAPABILITY,)
        return (*normal, *_m_rules_allocated_damage_riders.allocated_damage_rider_dependencies(value))
    return (*_m_damage_prevention_permission.unpreventability_payload_dependencies(value, coverage=mechanics),
            *_m_damage_death_exile_model.damage_death_exile_payload_dependencies(value, coverage=mechanics))


def _zone_choice_payload_dependencies(value):
    if not _MODS_LOADED:
        _load_lazy_modules()

    if (search := _m_rules_fixed_opponent_land_search.opponent_land_search_node_capabilities((value,), None, None, ())) is not None:
        if not search:
            raise ValueError("Malformed opponent land search descriptor")
        return search

    if colored := _m_rules_colored_permanent_sacrifice.all_colored_sacrifice_payload_dependencies(value):
        return colored

    if fights := _m_rules_created_token_fights.created_token_fight_payload_dependencies(value):
        return fights

    if library_reveal := _m_rules_apnap_library_reveals.library_reveal_round_payload_dependencies(value):
        return library_reveal

    if _m_rules_repeated_apnap_payment.is_payment_round(value):
        return _m_rules_repeated_apnap_payment.payment_round_payload_dependencies(value)


    if _m_rules_opponent_blight.uses_opponent_blight(value):
        _m_rules_opponent_blight.validate_opponent_blight_effect(value)
        return (_m_rules_opponent_blight.OPPONENT_BLIGHT_CAPABILITY,)


    if _m_rules_opponent_caster_discard_payment.uses_caster_discard_payment(value):
        _m_rules_opponent_caster_discard_payment.validate_caster_discard_payment(value)
        payment = _m_apnap_object_payment.APNAP_OBJECT_PAYMENT_CAPABILITY, _m_rules_opponent_caster_discard_payment.CASTER_DISCARD_PAYMENT_CAPABILITY
    else:
        payment = _m_apnap_object_payment.apnap_object_payment_dependencies(value)
    return (*payment,
            *_m_public_zone_moves.own_graveyard_type_return_dependencies(value),
            *_m_resolution_characteristic_model.chosen_creature_type_result_dependencies(value),
            *_m_semantic_runtime_chosen_characteristics.chosen_source_counter_anthem_dependencies(value),
            *_m_library_search_model.counted_search_bound_dependencies(value),
            *_m_variable_library_selection_model.variable_library_selection_payload_dependencies(value),
            *_m_reveal_until_library_selection_model.reveal_until_selection_payload_dependencies(value))


def _affected_quantity_payload_dependencies(
    value: Mapping[str, Any], *, mechanics: tuple[str, ...],
) -> tuple[str, ...] | None:
    if not _MODS_LOADED:
        _load_lazy_modules()
    if value.get("op") == _m_fixed_token_production.SEQUENTIAL_INVESTIGATE_OPERATION:
        count = _m_fixed_token_production.sequential_investigate_count(value)
        if _m_fixed_token_production.larger_hand_investigate_amount(count):
            return (_m_fixed_token_production.INVESTIGATE_CAPABILITY_ID,
                    _m_fixed_token_production.LARGER_HAND_INVESTIGATE_CAPABILITY, "condition.player.opponent_greater_metric")
        return (_m_fixed_token_production.INVESTIGATE_CAPABILITY_ID, *typed_result_amount_runtime_dependencies(count, mechanics=mechanics))
    if value.get("op") == _m_rules_blight_model.BLIGHT_OPERATION:
        _m_rules_blight_model.fixed_blight_amount(value)
        return (_m_rules_blight_model.BLIGHT_CAPABILITY,)
    if value.get("op") == _m_rules_endure_model.ENDURE_OPERATION:

        return _m_rules_endure_shapes.endure_payload_dependencies(value)
    if value == {"op": "shuffle_graveyard_bottom_random", "players": "$targets"}:
        # The reviewed legacy graveyard shuffle already owns its optional target group.
        return ()
    if value.get("players") == "$targets":
        return _m_rules_any_number_target_shapes.selected_player_payload_dependencies(value)
    if (value.get("op") == "choose_cards_apnap" and value.get("zone") == "hand"
            and value.get("then") == "exile" and value.get("predicate") is not None):
        if "grant_linked_normal_play" in value:
            from ..rules.special_node_shapes import combat_damage_hand_exile_linked_play_capabilities

            required = combat_damage_hand_exile_linked_play_capabilities(
                effects=(value,), target_schema=None, mechanic_ids=(),
            )
            if not required:
                raise ValueError("Linked combat-damage hand exile lacks its closed instruction")
            return required
        return _m_rules_affected_player_discard_capability_shapes.fixed_hand_exile_payload_dependencies(value)
    if _m_library_order_model.is_affected_hand_top_choice(value):
        return _m_rules_affected_player_discard_capability_shapes.fixed_hand_top_apnap_payload_dependencies(value)
    if value.get("op") == "draw" and isinstance(value.get("count"), Mapping):

        return (
            _m_rules_fractional_player_result_shapes.half_library_draw_payload_dependencies(value)
            or _m_rules_nonhand_cast_draw.nonhand_cast_draw_payload_dependencies(value)
            or None
        )
    if value.get("op") == "mill" and isinstance(value.get("count"), Mapping):
        return (
            _m_rules_mill_capability_shapes.opponent_hand_mill_payload_dependencies(value)
            or _m_rules_mill_capability_shapes.selected_graveyard_mill_payload_dependencies(value)
            or _m_rules_mill_capability_shapes.half_mill_payload_dependencies(value)
            or None
        )
    return None


def _scalar_amount_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()

    spec = _m_scalar_effect_amount_model.ScalarEffectAmountSpec.from_dict(value)
    origin_capabilities = {
        _m_scalar_effect_amount_model.ScalarAmountOrigin.REFLEXIVE_PAID_CREATURE: _m_reflexive_trigger_model.SELECTED_REFLEXIVE_SACRIFICE_CAPABILITY,
        _m_scalar_effect_amount_model.ScalarAmountOrigin.PAID_SACRIFICE_CREATURE: _m_scalar_effect_amount_model.PAID_SACRIFICE_STAT_CAPABILITY,
        _m_scalar_effect_amount_model.ScalarAmountOrigin.PAID_ACTIVATION_CREATURE: _m_activation_paid_characteristic_model.ACTIVATION_PAID_STAT_CAPABILITY,
        _m_scalar_effect_amount_model.ScalarAmountOrigin.PAID_SACRIFICE_MANA_VALUE: _m_scalar_effect_amount_model.PAID_SACRIFICE_MANA_VALUE_CAPABILITY,
        _m_scalar_effect_amount_model.ScalarAmountOrigin.CAST_SPELL_MANA_VALUE: _m_cast_event_amounts.CAST_MANA_VALUE_CAPABILITY,
    }
    required = {_m_scalar_effect_amount_model.SCALAR_AMOUNT_CAPABILITY, *spec.referenced_quantity_capabilities}
    if capability := origin_capabilities.get(spec.origin):
        required.add(capability)
    if spec.binding_id is not None:
        required.add(_m_query_effect_amount_model.DECLARED_AMOUNT_CAPABILITY)
    return tuple(sorted(required))


def _token_creation_payload_dependencies(value, mechanics):

    if not _MODS_LOADED:
        _load_lazy_modules()
    if value.get("op") == _m_rules_token_mill_repeat.TOKEN_MILL_REPEAT_OPERATION:
        return _m_rules_token_mill_repeat.TokenMillRepeatSpec.from_effect(value).capability_dependencies
    """Collect creation-specific counter, attachment, incubate and definition authority."""
    return tuple(sorted({cap for owners in (
        _m_created_token_counter_model.created_token_counter_payload_dependencies(value),
        _m_rules_attachment_actions.created_token_attachment_payload_dependencies(value),
        _m_incubate_model.incubate_payload_dependencies(value),
        _m_rules_token_creation_capability_shapes.token_definition_payload_dependencies(value,mechanics),
    ) for cap in owners}))


def _player_query_amount_runtime_dependencies(value):
    """Delegate closed player-bound values before walking their inner amounts."""
    if not _MODS_LOADED:
        _load_lazy_modules()
    for resolver in (_m_rules_current_life_effect_amounts.current_life_value_dependencies,_m_rules_turn_life_loss_recovery.turn_life_loss_value_dependencies,_m_rules_per_player_query_life.per_player_query_life_value_dependencies,_m_rules_per_player_query_damage.per_player_query_damage_value_dependencies,_m_rules_per_player_life_damage.per_player_life_damage_value_dependencies,_m_rules_target_player_query_amounts.target_player_query_value_dependencies):
        required=resolver(value)
        if required:return required
    return ()


def _fixed_alternative_price_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()

    return (
        *_m_rules_conditional_free_cast_shapes.conditional_free_cast_capabilities(value),
        *_m_public_alternative_costs.opponent_history_price_payload_dependencies(value),
        *_m_public_alternative_costs.live_attacking_price_payload_dependencies(value),
        *_m_public_alternative_costs.battlefield_creature_price_payload_dependencies(value),
        *_m_public_alternative_costs.creature_damage_price_payload_dependencies(value),
        *_m_public_alternative_costs.life_and_blue_hand_exile_price_payload_dependencies(value),
        *_m_public_alternative_costs.white_and_four_flying_taps_payload_dependencies(value),
    )


_descriptor_requirements: ContextVar[dict[tuple[bytes, tuple[str, ...]], tuple[str, ...]] | None] = ContextVar(
    "descriptor_requirements", default=None,
)


@contextmanager
def descriptor_requirement_snapshot():
    """Share exact successful descriptor checks during one synchronous rules load."""
    if _descriptor_requirements.get() is not None:
        yield
        return
    token = _descriptor_requirements.set({})
    try:
        yield
    finally:
        _descriptor_requirements.reset(token)


_SCALAR_TYPES = (str, bool, int, float)


def _children_dependencies(children, mechanics: tuple[str, ...]):
    found = set()
    for child in children:
        if child is None or type(child) in _SCALAR_TYPES:
            continue
        deps = typed_result_amount_runtime_dependencies(child, mechanics=mechanics)
        if deps:
            found.update(deps)
    return found


def typed_result_amount_runtime_dependencies(value: Any, *, mechanics: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Decode persisted public/scalar amounts without trusting annotations."""
    cache = _descriptor_requirements.get()
    vtype = type(value)
    if cache is None or (vtype is not dict and vtype is not list and vtype is not tuple):
        return _scan_typed_result_amount(value, mechanics=mechanics)
    try:
        key = marshal.dumps(value, 2), mechanics
        known = cache.get(key)
    except (TypeError, ValueError):
        return _scan_typed_result_amount(value, mechanics=mechanics)
    if known is not None:
        return known
    result = _scan_typed_result_amount(value, mechanics=mechanics)
    if len(cache) < 4096 and len(key[0]) <= 16 * 1024:
        cache[key] = result
    return result


def _scan_typed_result_amount(value: Any, *, mechanics: tuple[str, ...]) -> tuple[str, ...]:
    vtype = type(value)
    if vtype is dict:
        return _scan_typed_result_mapping(value, mechanics=mechanics)
    if vtype is list or vtype is tuple:
        deps = _children_dependencies(value, mechanics)
        return tuple(sorted(deps)) if deps else ()
    if value is None or vtype in _SCALAR_TYPES:
        return ()
    if isinstance(value, Mapping):
        return _scan_typed_result_mapping(value, mechanics=mechanics)
    if isinstance(value, (list, tuple)):
        deps = _children_dependencies(value, mechanics)
        return tuple(sorted(deps)) if deps else ()
    return ()


def _scan_typed_result_mapping(value: Mapping, *, mechanics: tuple[str, ...]) -> tuple[str, ...]:
    if not _MODS_LOADED:
        _load_lazy_modules()
    if announced_draw := _m_rules_announced_x_draw_replacement.announced_x_draw_replacement_payload_dependencies(value):
        return announced_draw
    if announced_tokens := _m_rules_announced_x_token_threshold.announced_x_token_threshold_payload_dependencies(value):
        return announced_tokens
    if shared_source := _m_rules_optional_draw_discard.source_shared_type_draw_discard_dependencies(value):
        return shared_source
    affected_quantity = _affected_quantity_payload_dependencies(value, mechanics=mechanics)
    if player_query := _player_query_amount_runtime_dependencies(value):return player_query
    if affected_quantity is not None:
        return affected_quantity
    kind = value.get('kind')
    if kind=='source_entry_x_amount':return _m_entry_x_amount_model.entry_x_amount_dependencies(value)
    returned=_m_rules_graveyard_self_return.graveyard_self_return_dependencies(value)
    if returned:return returned
    if destruction_result := _destruction_regeneration_payload_dependencies(value):
        return destruction_result
    action_result = _owned_operation_payload_dependencies(value)
    if action_result:
        return action_result
    alternative=_m_alternative_discard_model.alternative_discard_runtime_dependencies(value)
    if alternative:
        deps = _children_dependencies(value.values(), mechanics)
        deps.update(alternative)
        return tuple(sorted(deps))
    op = value.get('op')
    if op == 'creature_power_damage':
        if power_damage := _m_creature_power_damage_model.creature_power_damage_runtime_dependencies(value):
            return power_damage
    if op == 'apply_if_public_condition' and value.get('schema_version') == 12:
        _m_declared_cost_conditions.validate_declared_cost_instruction(value)
        deps = _children_dependencies(value.values(), mechanics)
        deps.add(_m_declared_cast_cost_model.DECLARED_CAST_COST_CAPABILITY)
        deps.add('resolution.effect.public_condition')
        return tuple(sorted(deps))
    if op == _m_discard_result_model.DISCARD_RESULT_OPERATION:
        _m_discard_result_model.validate_discard_draw(value)
        return (_m_discard_result_model.DISCARD_RESULT_CAPABILITY,)
    untap = _m_rules_untargeted_untap_shapes.untargeted_untap_payload_dependencies(value)
    if untap:return untap
    library_order=_m_rules_library_order_shapes.library_order_payload_dependencies(value)
    if library_order:return library_order
    history = _m_public_history_query_model.public_history_query_dependencies(value) if (
        'history_query' in value or kind in {'history_count_at_least', 'history_count_at_most'}
        or value.get('fact') == _m_public_history_query_model.TOKEN_CREATION_FACT
    ) else ()
    if value.get('field')==_m_spell_history_ordinal_model.QUALIFIED_SPELL_ORDINAL_FIELD:history=(*history,*_m_spell_history_ordinal_model.qualified_spell_ordinal_dependencies(value))
    if value.get('field') == _m_rules_x_cost_spell_history.X_COST_SPELL_NUMBER_CONTEXT:
        history = (*history, *_m_rules_x_cost_spell_history.first_x_cost_trigger_dependencies(value))
    if history:
        deps = _children_dependencies(value.values(), mechanics)
        deps.update(history)
        return tuple(sorted(deps))
    modal = _m_rules_modal_node_capabilities.modal_schema_runtime_dependencies(value, allow_pawprint_draw=_m_pawprint_modes.PAWPRINT_MECHANIC in mechanics)
    if modal:
        deps = _children_dependencies(value.values(), mechanics)
        deps.update(modal)
        return tuple(sorted(deps))
    all_kinds=_m_rules_all_kind_counter_shapes.all_kind_counter_payload_dependencies(value)
    if all_kinds:
        deps = _children_dependencies(value.values(), mechanics)
        deps.update(all_kinds)
        return tuple(sorted(deps))
    counter_targets=_m_rules_counter_target_set_shapes.quantified_counter_payload_dependencies(value)
    if counter_targets:
        deps = _children_dependencies(value.values(), mechanics)
        deps.update(counter_targets)
        return tuple(sorted(deps))
    handler_id = value.get('handler_id')
    if handler_id == _m_target_count_cost_model.TARGET_COUNT_COST_HANDLER:
        _m_target_count_cost_model.FixedManaPerTargetCostSpec.from_dict(value['target_cost'])
        return (_m_target_count_cost_model.TARGET_COUNT_COST_CAPABILITY,)
    if kind == _m_target_cardinality.SELECTED_TARGET_COUNT_KIND:
        _m_target_cardinality.validate_selected_target_count(value)
        return (_m_target_cardinality.ANY_NUMBER_TARGET_CAPABILITY,)
    own = _m_static_player_restriction_model.static_player_restriction_capabilities(value) if 'player_restriction' in value else ()
    own_set = set(own) if own else None
    def _add(extra):
        nonlocal own_set
        if extra:
            if own_set is None:
                own_set = set(extra)
            else:
                own_set.update(extra)
    _add(_m_life_gain_permission.life_gain_prohibition_payload_dependencies(value,coverage=mechanics))
    _add(_counter_payload_dependencies(value, mechanics))
    _add(_damage_payload_dependencies(value, mechanics))
    if kind == 'legend_rule_exemption':
        _add(_m_legend_rule_model.legend_rule_payload_dependencies(value))
    _add(_m_rules_casting_additional_cost_groups.selected_zone_cost_payload_dependencies(value))
    _add(_m_fixed_effect_payment.fixed_payment_payload_dependencies(value))
    _add(_m_resolution_mana_model.resolution_mana_choice_dependencies(value))
    _add(_m_rules_commander_keyword_grants.commander_permanent_query_dependencies(value))
    _add(_token_creation_payload_dependencies(value,mechanics))
    _add(_m_discover_model.discover_payload_dependencies(value))
    _add(_zone_choice_payload_dependencies(value))
    _add(_m_library_battlefield_model.library_battlefield_payload_dependencies(value))
    _add(_m_public_zone_quantity_model.public_zone_quantity_dependencies(value))
    _add(_m_prevention_recipient_sets.prevention_recipient_set_dependencies(value))
    _add(_m_attached_prevention_model.attached_prevention_dependencies(value))
    _add(_m_attachment_references.attachment_information_payload_dependencies(value))
    _add(_m_ability_source_information.ability_source_filter_dependencies(value))
    _add(_m_designation_prevention.designation_predicate_dependencies(value))
    _add(_m_rules_attacking_token_results.attacking_token_payload_dependencies(value))
    _add(_m_rules_created_token_cleanup_shapes.created_token_cleanup_payload_dependencies(value))
    _add(_m_rules_target_controller_prevention.targeted_controller_prevention_dependencies(value))
    _add(_m_source_prevention.source_prevention_dependencies(value))
    _add(_m_conditional_recipient_model.conditional_recipient_capabilities(value))
    _add(_m_public_zone_condition_model.public_zone_condition_capabilities(value))
    _add(_m_untap_step.conditional_untap_scope_dependencies(value))
    _add(_fixed_alternative_price_dependencies(value))
    _add(_m_semantic_runtime_quantified_anthems.recipient_attack_anthem_dependencies(value))
    _add(_m_semantic_runtime_quantified_anthems.dual_zone_subtype_anthem_dependencies(value))
    _add(_m_land_entry_condition_model.land_entry_condition_capabilities(value))
    if handler_id==_m_nonmana_kicker.NONMANA_KICKER_HANDLER:
        _add(_m_nonmana_kicker.nonmana_kicker_dependencies(_m_nonmana_kicker.FixedNonmanaKickerSpec.from_dict(value['kicker'])))
    if kind == 'public_quantity_mana':
        return _m_public_quantity_mana_model.PublicQuantityManaOutput.from_dict(value).capability_dependencies
    if kind == _m_query_effect_amount_model.PUBLIC_QUERY_AMOUNT_KIND:
        deps = own_set if own_set is not None else set()
        deps.update(_m_query_effect_amount_model.public_query_amount_runtime_dependencies(value))
        return tuple(sorted(deps))
    if kind == "source_counter_token_threshold":
        from ..rules import source_counter_token_threshold

        return source_counter_token_threshold.payload_dependencies(value, mechanics)
    if kind == 'scalar_effect_amount':
        return _scalar_amount_payload_dependencies(value)
    deps = _children_dependencies(value.values(), mechanics)
    if own_set is not None:
        deps.update(own_set)
    return tuple(sorted(deps)) if deps else ()
