//! Python extension crate (`np-python`, cdylib module `_np_rules_native`).
//!
//! Restores the complete pre-extraction `_np_rules_native` PyO3 contract
//! (all 44 ABI constants, 41 non-ABI constants, 1,308 functions, 97 classes,
//! and `NativeGameCatalog`/`NativeGame` behind `native-game`) over the pure-Rust
//! `np-rules-native` engine crate.

#![recursion_limit = "256"]
#![allow(unused_imports)] // Generated full-module re-export header during Phase 5.1 convergence.

use pyo3::prelude::*;
use pyo3::types::{PyAny, PyDict, PyString, PyTuple, PyType};

mod activated_companion;
mod activation_restriction_text;
mod affected_permanents_py;
mod affected_player_damage_multiplier;
mod announced_creature_sacrifice_py;
mod attacker_cadet;
mod borg_assimilation;
mod c10_port_c;
mod c10_turn_history;
mod c8_turn_results;
mod c9_reveal_partition;
mod capability_closure_py;
mod cast_amass;
mod cast_locked_quantity_py;
mod cast_origin_conditions;
mod cast_spell_color_counters;
mod chosen_name_land_grant_py;
mod chosen_type_result_grammar;
mod coin_stack_control;
mod color_deficiency_destruction_py;
mod combat_cast_window_py;
mod combat_enchantment_copy;
mod combat_source_power_subtype;
mod command_storm_grant;
mod commander_entry_counter_riders_py;
mod commander_spend_scry_py;
mod committed_creature_combat_life;
mod committed_creature_death;
mod committed_damage_riders_py;
mod continuous_layers_py;
mod control_layer;
mod controlled_connive_trigger;
mod controller_counter_attack_amount;
mod controller_death_entry_counters;
mod convoke_py;
mod convoked_connive;
mod counter_power_tax;
mod death_or_exile;
mod death_toughness_return;
mod delayed_death_returns;
mod eminence_sphinx_cost;
mod end_step_counter_reward;
mod enduring_story;
mod entrant_counter_branch;
mod entry_opponents_destroy_reflexive;
mod equipped_attacker_power_damage;
mod equipped_damage_window;
mod ertai_entry_modes;
mod event_player_draw_templates;
mod exile_distributed_copy;
mod exiled_power;
mod experience_quantities_py;
mod experience_wards_py;
mod first_cast_cascade;
mod first_cast_reveal;
mod first_equipped_combat_phase;
mod first_main_named_copy;
mod fixed_damage_life_sequences_py;
mod fixed_effect_clause_sequences;
mod florian_top_selection;
mod generated_decoders_py;
mod generated_intent_dispatch;
mod generated_rules_py;
mod generated_wire_py;
mod graveyard_arrival_batch_py;
mod graveyard_creature_destination_grammar;
mod graveyard_departure_draw;
mod graveyard_entry_cast;
mod graveyard_exile_characteristics;
mod graveyard_subtype_play;
mod graveyard_type_cost_grammar;
mod grouped_permanent_return;
mod harness_py;
mod hybrid_warp_py;
mod impulse_access_templates;
mod land_entry_damage_mana;
mod land_mana_replacement;
mod layer_order_py;
mod legendary_live_token;
mod legendary_play_draw_life;
mod level_up;
mod library_search_permission;
mod life_gained_reanimation;
mod linked_emblem_play_py;
mod live_battlefield_count_grammar;
mod main_phase_attack_untap;
mod mana_search_py;
mod mana_source_counter_result;
mod mirran_phyrexian_faction;
mod mixed_stack_counter_target;
mod monarch_combat_creatures;
mod monarch_upkeep_tokens;
mod mythos_keep_types;
mod named_counter_activation_x_py;
mod named_three_mana_token;
mod narset_loyalty;
mod navigator_search_py;
mod noncombat_opponent_damage_draw;
mod object_query_py;
mod opponent_block_control;
mod opponent_land_prefix;
mod opponent_player_protection;
mod opponent_power_treasure;
mod opponent_total_free_cast;
mod opponents_attacked_py;
mod ordered_mana_py;
mod ordered_upkeep_power_results;
mod other_attacker_power_py;
mod own_combat_free_cast;
mod own_turn_life_loss_replacement;
mod own_turn_life_price;
mod owned_graveyard_land_arrivals;
mod owned_subtype_turn_death;
mod owner_bottom_batch_py;
mod paid_graveyard_artifact_copy;
mod paired_counter_sets;
mod paired_kicker_py;
mod paired_land_search_py;
mod planar_vote_py;
mod plot_cost_reduction;
mod poison_private_exile;
mod priority_py;
mod procedure_variants;
mod protected_target_tax;
mod public_board_mana;
mod python_ability_fragment_models;
mod python_ability_fragments;
mod python_activation_price_compiler;
mod python_activation_price_models;
mod python_activation_restriction_text;
mod python_affected_player_damage_multiplier;
mod python_affected_sacrifice_alternative;
mod python_announced_graveyard_animation;
mod python_announced_mana_value_compiler;
mod python_announced_mana_value_quote;
mod python_announced_mana_value_rules;
mod python_attachment_reassignment;
mod python_c10_bounty;
mod python_c10_defensive;
mod python_c10_neyith;
mod python_c10_port_a;
mod python_c10_zack;
mod python_canonical_wire;
mod python_cast_amass;
mod python_cast_spell_color_counters;
mod python_coin_stack_control;
mod python_color_cast_land_counter;
mod python_combat_recipient_goad;
mod python_command_storm_grant;
mod python_committed_tap;
mod python_compiled_activation;
mod python_compiled_fragment_selection;
mod python_convoked_connive;
mod python_cost_choice_wire;
mod python_counter_paid_wizard;
mod python_counter_power_tax;
mod python_countered_death_land;
mod python_current_base_power_counters;
mod python_current_face_keywords;
mod python_damage_event_bindings;
mod python_deck;
mod python_declaration_wire;
mod python_delayed_death_returns;
mod python_departing_attacking_token;
mod python_destruction_compiler;
mod python_destruction_intents;
mod python_destruction_sets;
mod python_destruction_shapes;
mod python_discard_shortfall;
mod python_effect_shape;
mod python_effective_card_cache_py;
mod python_entry_characteristic_plans;
mod python_entry_copy_identity;
mod python_entry_transition_results;
mod python_event_player_choice_compiler;
mod python_event_player_draw_templates;
mod python_event_player_targets;
mod python_evidence;
mod python_first_cast_cascade;
mod python_first_combat_outcomes;
mod python_first_tap_untap;
mod python_fixed_effect_payment_contracts;
mod python_fixed_effect_payment_spec;
mod python_fixed_payment_choices;
mod python_fixed_payment_shapes;
mod python_fixed_stat_multiplier;
mod python_fixed_target_set;
mod python_frozen_value;
#[cfg(feature = "native-game")]
mod python_game;
mod python_graveyard_attached_return;
mod python_graveyard_choice_runtime;
mod python_graveyard_return_compiler;
mod python_graveyard_return_rules;
mod python_graveyard_subtype_play;
mod python_impulse_access_templates;
mod python_legendary_death_copy;
mod python_legendary_hand_reveal;
mod python_legendary_play_draw_life;
mod python_linked_death_copy;
mod python_main_phase_attack_untap;
mod python_mana_pricing;
mod python_mana_solver;
mod python_mana_value_exile;
mod python_miracle_x;
mod python_monarch_upkeep_tokens;
mod python_noncombat_opponent_damage_draw;
mod python_opponent_damage_target;
mod python_opponent_event_mana_payment;
mod python_opponent_land_counter;
mod python_opponent_land_prefix;
mod python_opposing_token_copy;
mod python_oracle_selection;
mod python_outcome_templates;
mod python_own_combat_free_cast;
mod python_own_turn_life_loss_replacement;
mod python_owned_graveyard_land_arrivals;
mod python_paid_sacrifice_amounts;
mod python_paired_counter_sets;
mod python_per_player_target_sets;
mod python_plot_cost_reduction;
mod python_power_aggregate;
mod python_projection_delta;
mod python_protection;
mod python_protection_fragments;
mod python_qualified_destruction;
mod python_read_copy;
mod python_receiver_union_queries;
mod python_recruit_rules;
mod python_recursion;
mod python_regex_prefilter;
mod python_relative_exile_protection;
mod python_relative_power_rules;
mod python_resolution_choice_wires;
mod python_ring_legendary_color_search;
mod python_room_unlock;
mod python_sacrifice_lesser_return;
mod python_sacrifice_source_power;
mod python_saved_deck_card;
mod python_scalar_amount_model;
mod python_scalar_amount_runtime;
mod python_scalar_bridge;
mod python_scalar_effect_amounts;
mod python_scoped_committed_mill;
mod python_selected_draw_life_rules;
mod python_semantic_snapshot;
mod python_source_attack_power_stats;
mod python_source_power_legendary_search;
mod python_source_qualified_damage_double;
mod python_stat_untap_templates;
mod python_static_presence;
mod python_target_animation;
mod python_target_player_sequences;
mod python_temporary_interaction_compiler;
mod python_temporary_interaction_shapes;
mod python_temporary_interactions;
mod python_temur_sultai_faction;
mod python_token_copy_batches;
mod python_token_copy_compiler;
mod python_token_copy_exceptions;
mod python_token_copy_recipes;
mod python_token_copy_references;
mod python_token_definition_alternatives;
mod python_treasure_cast_results;
mod python_unique_enchantment_copy;
mod python_unit_mana;
mod python_victory_scope;
mod python_zone_transition_model;
mod qualified_zone_event_bindings;
mod reanimation_qualities_py;
mod receiver_union_queries;
mod recruit_rules;
mod revealed_land_hand_py;
mod revealed_land_or_draw;
mod ring_legendary_color_search;
mod sacrifice_lesser_return;
mod sacrifice_source_power;
mod saga_combat_loss_grant;
mod saga_lore_reward;
mod same_turn_occurrence_draw;
mod selected_draw_life_rules;
mod small_cardinal;
mod source_attack_power_stats;
mod source_counter_cast_py;
mod source_counter_damage_quantity;
mod source_power_legendary_search;
mod source_threshold_cast_counter;
mod spare_creature_destruction;
mod stat_untap_templates;
mod state_based_py;
mod storage_mana_py;
mod stun_removal_permission_py;
mod tap_mill_turn_play_grammar;
mod target_mana_value_tokens;
mod target_matching_py;
mod target_player_sequences;
mod targeted_greatest_mana;
mod terminal_spell_move;
mod three_subtype_library;
mod time_travel_py;
mod token_attack_play;
mod token_copy_by_subtype;
mod treasure_cast_results;
mod triggered_creature_token_movement;
mod triggered_mana_variants_py;
mod turn_retained_color_py;
mod type_cast_grant_py;
mod tyvar_elf;
mod ultimatum_search;
mod ward_waterbend;

#[pyfunction]
fn native_paid_counter_price(x: u32) -> Option<u32> {
    _np_rules_native::variable_counter_allocation::counter_payment(x, 2).map(|payment| payment.generic)
}

#[pyfunction]
fn native_counter_slots(total: u32, shares: Vec<u32>, live: Vec<bool>) -> Option<Vec<Option<u32>>> {
    _np_rules_native::variable_counter_allocation::counter_slots(total, &shares, &live)
}

#[pymodule(name = "_np_rules_native")]
fn np_rules_native_module(module: &Bound<'_, PyModule>) -> PyResult<()> {
    #[cfg(feature = "native-game")]
    python_game::register(module)?;

    module.add_function(wrap_pyfunction!(navigator_search_py::python::rank, module)?)?;
    module.add_function(wrap_pyfunction!(exiled_power::exiled_power_by_controller, module)?)?;
    module.add_function(wrap_pyfunction!(native_paid_counter_price, module)?)?;
    module.add_function(wrap_pyfunction!(native_counter_slots, module)?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::native_opponent_top_three_next_turn_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        mirran_phyrexian_faction::native_mirran_phyrexian_family,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        mirran_phyrexian_faction::native_mirran_phyrexian_branch,
        module
    )?)?;
    mana_source_counter_result::register(module)?;
    module.add_function(pyo3::wrap_pyfunction!(storage_mana_py::storage_split, module)?)?;
    commander_spend_scry_py::register(module)?;
    module.add_function(wrap_pyfunction!(
        fixed_effect_clause_sequences::independent_clause_separator,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        fixed_effect_clause_sequences::split_fixed_effect_sentences,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        fixed_effect_clause_sequences::source_counter_and_opponent_damage_subject,
        module
    )?)?;
    equipped_damage_window::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::clone_plain_json,
        module
    )?)?;
    source_counter_cast_py::register(module)?;
    source_counter_damage_quantity::register(module)?;
    source_threshold_cast_counter::register(module)?;
    qualified_zone_event_bindings::register(module)?;
    terminal_spell_move::register(module)?;
    procedure_variants::register(module)?;
    cast_origin_conditions::register(module)?;
    cast_locked_quantity_py::register(module)?;
    committed_creature_combat_life::register(module)?;
    committed_creature_death::register(module)?;
    controller_counter_attack_amount::register(module)?;
    graveyard_departure_draw::register(module)?;
    land_entry_damage_mana::register(module)?;
    library_search_permission::register(module)?;
    end_step_counter_reward::register(module)?;
    paid_graveyard_artifact_copy::register(module)?;
    graveyard_exile_characteristics::register(module)?;
    land_mana_replacement::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_target_player_sequences::fixed_clause_mechanics,
        module
    )?)?;
    same_turn_occurrence_draw::register(module)?;
    equipped_attacker_power_damage::register(module)?;
    protected_target_tax::register(module)?;
    first_equipped_combat_phase::register(module)?;
    triggered_creature_token_movement::register(module)?;
    spare_creature_destruction::register(module)?;
    controller_death_entry_counters::register(module)?;
    live_battlefield_count_grammar::register(module)?;
    saga_combat_loss_grant::register(module)?;
    chosen_type_result_grammar::register(module)?;
    target_mana_value_tokens::register(module)?;
    color_deficiency_destruction_py::register(module)?;
    entrant_counter_branch::register(module)?;
    named_three_mana_token::register(module)?;
    saga_lore_reward::register(module)?;
    graveyard_type_cost_grammar::register(module)?;
    grouped_permanent_return::register(module)?;
    ordered_upkeep_power_results::register(module)?;
    graveyard_creature_destination_grammar::register(module)?;
    life_gained_reanimation::register(module)?;
    tap_mill_turn_play_grammar::register(module)?;
    entry_opponents_destroy_reflexive::register(module)?;
    paired_land_search_py::register(module)?;
    revealed_land_hand_py::register(module)?;
    three_subtype_library::register(module)?;
    death_toughness_return::register(module)?;
    exile_distributed_copy::register(module)?;
    opponent_player_protection::register(module)?;
    owned_subtype_turn_death::register(module)?;
    combat_source_power_subtype::register(module)?;
    other_attacker_power_py::register(module)?;
    combat_enchantment_copy::register(module)?;
    poison_private_exile::register(module)?;
    enduring_story::register(module)?;
    targeted_greatest_mana::register(module)?;
    opponent_total_free_cast::register(module)?;
    own_turn_life_price::register(module)?;
    python_mana_value_exile::register(module)?;
    first_main_named_copy::register(module)?;
    activated_companion::register(module)?;
    eminence_sphinx_cost::register(module)?;
    ward_waterbend::register(module)?;
    level_up::register(module)?;
    florian_top_selection::register(module)?;
    first_cast_reveal::register(module)?;
    token_attack_play::register(module)?;
    mythos_keep_types::register(module)?;
    ertai_entry_modes::register(module)?;
    opponent_block_control::register(module)?;
    narset_loyalty::register(module)?;
    ultimatum_search::register(module)?;
    controlled_connive_trigger::register(module)?;
    monarch_combat_creatures::register(module)?;
    attacker_cadet::register(module)?;
    death_or_exile::register(module)?;
    graveyard_entry_cast::register(module)?;
    opponent_power_treasure::register(module)?;
    legendary_live_token::register(module)?;
    token_copy_by_subtype::register(module)?;
    tyvar_elf::register(module)?;
    borg_assimilation::register(module)?;
    planar_vote_py::register(module)?;
    c8_turn_results::register(module)?;
    python_resolution_choice_wires::register(module)?;
    python_regex_prefilter::register(module)?;
    c9_reveal_partition::register(module)?;
    c10_turn_history::register(module)?;
    python_c10_port_a::register(module)?;
    c10_port_c::register(module)?;
    python_temur_sultai_faction::register(module)?;
    module.add_class::<python_c10_bounty::C10Bounty>()?;
    module.add_class::<python_c10_defensive::C10Defensive>()?;
    module.add_class::<python_c10_neyith::C10Neyith>()?;
    module.add_class::<python_c10_zack::C10Zack>()?;
    python_color_cast_land_counter::register(module)?;
    revealed_land_or_draw::register(module)?;
    mixed_stack_counter_target::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_saved_deck_card::resolve_saved_deck_card,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_saved_deck_card::saved_deck_artwork_faces,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_saved_deck_card::project_saved_token_oracles,
        module
    )?)?;
    module.add("STATE_BASED_ABI", 1)?;
    module.add("LOCKED_EFFECTS_ABI", 1)?;
    module.add("SCOPED_LAYER_CACHE_ABI", 3)?;
    module.add("CONVOKE_SEARCH_ABI", 3)?;
    module.add(
        "CONVOKE_MANA_KEYS",
        PyTuple::new(module.py(), _np_rules_native::convoke::MANA_KEYS)?,
    )?;
    module.add(
        "CONVOKE_PAYMENT_SYMBOLS",
        PyTuple::new(module.py(), _np_rules_native::convoke::PAYMENT_SYMBOLS)?,
    )?;
    module.add_function(wrap_pyfunction!(convoke_py::convoke_remainders, module)?)?;
    module.add_class::<convoke_py::ConvokeSearch>()?;
    module.add_function(wrap_pyfunction!(convoke_py::convoke_search, module)?)?;
    module.add("MANA_SEARCH_ABI", 3)?;
    python_mana_solver::register(module)?;
    module.add(
        "MANA_SEARCH_COLORS",
        PyTuple::new(module.py(), _np_rules_native::mana_search::COLORS)?,
    )?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::select_unit_mana_sources,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::unrestricted_snow_payment,
        module
    )?)?;
    module.add("MANA_FUNDING_BUNDLES_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        commander_entry_counter_riders_py::commander_entry_counter_riders,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        named_counter_activation_x_py::python::named_counter_activation_x,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        chosen_name_land_grant_py::chosen_name_lands,
        module
    )?)?;
    module.add_class::<python_unit_mana::ExactManaPayments>()?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::exact_mana_payments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::exact_mana_payments_from_demand,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::ordered_fixed_mana_from_fields,
        module
    )?)?;
    module.add("ORDINARY_MANA_PAYMENT_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::pay_ordinary_mana,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_mana_pricing::reduce_ordinary_mana_dict,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_mana_pricing::stock_ordinary_activation_prices,
        module
    )?)?;
    module.add("UNIT_MANA_QUOTE_ABI", 1)?;
    module.add_class::<python_unit_mana::PreparedUnitManaQuote>()?;
    module.add_class::<python_unit_mana::PreparedFixedManaQuote>()?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::prepare_fixed_mana_quote,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::prepare_unit_mana_quote,
        module
    )?)?;
    module.add("TRIGGERED_MANA_CHOICE_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        triggered_mana_variants_py::triggered_mana_choices,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        triggered_mana_variants_py::matches_controller_nonland_tap_mana,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        triggered_mana_variants_py::is_nonland_mana_permanent,
        module
    )?)?;
    module.add("TARGET_ASSIGNMENT_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        target_matching_py::target_assignment_feasible,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        target_matching_py::target_assignments_feasible,
        module
    )?)?;
    module.add("LINKED_TARGET_PAIR_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        target_matching_py::same_controller_target_pair,
        module
    )?)?;
    module.add("COMMAND_WIRE_ABI", 1)?;
    module.add("GENERATED_RULES_ABI", 2)?;
    module.add("GENERATED_WIRE_ABI", 1)?;
    module.add("GENERATED_DECODERS_ABI", 1)?;
    module.add("CHARACTERISTIC_READ_COPY_ABI", 2)?;
    module.add("FROZEN_SLOT_SNAPSHOT_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::ordered_record_json_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::pack_plain_journal_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::index_static_effect_sources,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::select_eligible_static_effects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::effects_remove_static_components,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::compiled_fragment_scopes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_activation::prepared_activation_faces,
        module
    )?)?;
    module.add("SELECTIVE_CHARACTERISTIC_ABI", 2)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::lookup_cached_characteristic_scalar,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::project_cached_characteristic_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::project_owned_characteristic_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        state_based_py::world_timestamp_changes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::prepare_priority_pass,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::commit_priority_pass,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::priority_cast_candidate_objects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::is_unmodified_plain_land_cast_skip,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::assemble_priority_action_catalog,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::clone_priority_catalog_value,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::offer_uses_concealed_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::filter_concealed_offers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::prepare_oracle_program_bucket,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::uncached_battlefield_catalog_ids,
        module
    )?)?;
    module.add("ORACLE_PROGRAM_SELECTION_ABI", 2)?;
    module.add_class::<python_damage_event_bindings::DamageEventBindings>()?;
    module.add_class::<python_graveyard_choice_runtime::GraveyardChoiceRuntime>()?;
    module.add_class::<python_graveyard_return_compiler::GraveyardReturnChoiceCompiler>()?;
    module.add_class::<python_graveyard_return_rules::GraveyardReturnRules>()?;
    module.add_class::<python_paid_sacrifice_amounts::PaidSacrificeAmountCompiler>()?;
    module.add_class::<python_per_player_target_sets::PerPlayerTargetCompiler>()?;
    module.add_class::<python_scalar_effect_amounts::ScalarEffectAmountCompiler>()?;
    module.add_class::<python_scalar_amount_model::ScalarAmountDescriptor>()?;
    module.add_class::<python_scalar_amount_runtime::ScalarAmountRuntime>()?;
    module.add_class::<python_target_animation::TargetAnimation>()?;
    module.add_class::<python_legendary_death_copy::LegendaryDeathCopy>()?;
    module.add_class::<python_linked_death_copy::LinkedDeathCopy>()?;
    module.add_class::<python_zone_transition_model::ZoneTransitionModel>()?;
    module.add_class::<python_affected_sacrifice_alternative::AffectedSacrificeAlternative>()?;
    module.add_class::<python_event_player_choice_compiler::EventPlayerChoiceCompiler>()?;
    module.add_class::<python_opponent_event_mana_payment::OpponentEventManaPayment>()?;
    module.add_class::<python_fixed_effect_payment_contracts::FixedEffectPaymentContracts>()?;
    module.add_class::<python_fixed_effect_payment_spec::FixedEffectPaymentModel>()?;
    module.add_class::<python_fixed_payment_shapes::FixedPaymentShapes>()?;
    module.add_class::<python_fixed_payment_choices::FixedPaymentChoice>()?;
    module.add_class::<python_announced_graveyard_animation::AnnouncedGraveyardAnimation>()?;
    module.add_class::<python_announced_mana_value_compiler::AnnouncedManaValueTargetCompiler>()?;
    module.add_class::<python_announced_mana_value_rules::AnnouncedManaValueTargets>()?;
    module.add_class::<python_announced_mana_value_quote::AnnouncedManaValueQuote>()?;
    module.add_class::<python_fixed_target_set::FixedTargetSet>()?;
    module.add_class::<python_entry_characteristic_plans::EntryCharacteristicPlans>()?;
    module.add_class::<python_entry_copy_identity::EntryCopyIdentity>()?;
    module.add_class::<python_entry_transition_results::EntryTransitionResults>()?;
    module.add_class::<python_event_player_targets::EventPlayerTargets>()?;
    module.add_class::<python_unique_enchantment_copy::UniqueEnchantmentCopy>()?;
    module.add_class::<python_graveyard_attached_return::GraveyardAttachedReturn>()?;
    module.add_class::<python_scoped_committed_mill::ScopedCommittedMill>()?;
    module.add_class::<python_source_qualified_damage_double::SourceQualifiedDamageDouble>()?;
    module.add_class::<python_current_base_power_counters::CurrentBasePowerCounters>()?;
    module.add_class::<python_combat_recipient_goad::CombatRecipientGoad>()?;
    module.add_class::<python_countered_death_land::CounteredDeathLand>()?;
    module.add_class::<python_attachment_reassignment::AttachmentReassignment>()?;
    module.add_class::<python_relative_power_rules::RelativePowerRules>()?;
    module.add_class::<python_relative_exile_protection::RelativeExileProtection>()?;
    module.add_class::<python_opponent_damage_target::OpponentDamageTarget>()?;
    module.add_class::<python_counter_paid_wizard::CounterPaidWizard>()?;
    module.add_function(wrap_pyfunction!(
        python_counter_paid_wizard::next_main_colorless_mana,
        module
    )?)?;
    module.add_class::<python_token_copy_batches::TokenCopyBatches>()?;
    module.add_class::<python_token_copy_compiler::TokenCopyCompiler>()?;
    module.add_class::<python_token_copy_exceptions::TokenCopyExceptions>()?;
    module.add_class::<python_token_copy_recipes::TokenCopyRecipes>()?;
    module.add_class::<python_token_copy_references::TokenCopyReferences>()?;
    module.add_class::<python_destruction_compiler::DestructionCompiler>()?;
    module.add_class::<python_destruction_intents::DestructionIntents>()?;
    module.add_class::<python_destruction_sets::DestructionSetRuntime>()?;
    module.add_class::<python_destruction_shapes::DestructionShapes>()?;
    module.add_class::<python_qualified_destruction::QualifiedDestruction>()?;
    module.add_class::<python_outcome_templates::OutcomeTemplates>()?;
    module.add_class::<python_victory_scope::VictoryScope>()?;
    module.add_class::<python_activation_price_compiler::ActivationPriceCompiler>()?;
    module.add_class::<python_activation_price_models::ActivationPriceModels>()?;
    module.add_class::<python_room_unlock::RoomUnlock>()?;
    module.add_class::<python_protection::TypedProtection>()?;
    module.add_class::<python_protection_fragments::ProtectionFragments>()?;
    module.add_class::<python_ability_fragment_models::AbilityFragmentModels>()?;
    module.add_class::<python_temporary_interactions::TemporaryInteractions>()?;
    module.add_class::<python_temporary_interaction_shapes::TemporaryInteractionShapes>()?;
    module.add_class::<python_temporary_interaction_compiler::TemporaryInteractionCompiler>()?;
    module.add_function(wrap_pyfunction!(
        python_receiver_union_queries::compile_fixed_receiver_union,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_receiver_union_queries::compile_characteristic_receiver_union,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_receiver_union_queries::compile_relative_characteristic_receiver,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_target_player_sequences::compile_fixed_player_sequence,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_target_player_sequences::is_opponent_sacrifice_discard_trigger,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_target_player_sequences::compose_opponent_sacrifice_discard,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_target_player_sequences::target_player_node_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_target_player_sequences::target_player_runtime_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::graveyard_price_impulse,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::parse_impulse_access_template,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::impulse_access_template_id,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::compile_impulse_access_template,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::is_upkeep_exile_type_tokens,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::is_shuffled_top_free_play,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::impulse_activation_gate_dependency_scope,
        module
    )?)?;
    python_stat_untap_templates::register(module)?;
    python_recruit_rules::register(module)?;
    python_event_player_draw_templates::register(module)?;
    python_delayed_death_returns::register(module)?;
    python_treasure_cast_results::register(module)?;
    announced_creature_sacrifice_py::register(module)?;
    combat_cast_window_py::register(module)?;
    time_travel_py::register(module)?;
    owner_bottom_batch_py::register(module)?;
    opponents_attacked_py::register(module)?;
    turn_retained_color_py::register(module)?;
    graveyard_arrival_batch_py::register(module)?;
    reanimation_qualities_py::register(module)?;
    type_cast_grant_py::register(module)?;
    python_activation_restriction_text::register(module)?;
    module.add_function(wrap_pyfunction!(
        fixed_damage_life_sequences_py::split_fixed_damage_life_clauses,
        module
    )?)?;
    python_paired_counter_sets::register(module)?;
    python_selected_draw_life_rules::register(module)?;
    python_source_attack_power_stats::register(module)?;
    python_main_phase_attack_untap::register(module)?;
    python_cast_amass::register(module)?;
    python_monarch_upkeep_tokens::register(module)?;
    python_legendary_play_draw_life::register(module)?;
    python_owned_graveyard_land_arrivals::register(module)?;
    python_own_turn_life_loss_replacement::register(module)?;
    python_affected_player_damage_multiplier::register(module)?;
    python_command_storm_grant::register(module)?;
    python_ring_legendary_color_search::register(module)?;
    python_noncombat_opponent_damage_draw::register(module)?;
    python_cast_spell_color_counters::register(module)?;
    python_own_combat_free_cast::register(module)?;
    python_source_power_legendary_search::register(module)?;
    python_miracle_x::register(module)?;
    python_plot_cost_reduction::register(module)?;
    stun_removal_permission_py::register(module)?;
    python_counter_power_tax::register(module)?;
    python_sacrifice_lesser_return::register(module)?;
    python_graveyard_subtype_play::register(module)?;
    python_opponent_land_prefix::register(module)?;
    python_fixed_stat_multiplier::register(module)?;
    python_opponent_land_counter::register(module)?;
    python_convoked_connive::register(module)?;
    python_first_cast_cascade::register(module)?;
    python_coin_stack_control::register(module)?;
    python_sacrifice_source_power::register(module)?;
    python_departing_attacking_token::register(module)?;
    python_current_face_keywords::register(module)?;
    python_first_tap_untap::register(module)?;
    python_first_combat_outcomes::register(module)?;
    python_legendary_hand_reveal::register(module)?;
    python_token_definition_alternatives::register(module)?;
    python_opposing_token_copy::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::select_applicable_static_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::prepare_oracle_program_groups,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::select_oracle_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::select_scoped_oracle_programs,
        module
    )?)?;
    module.add("TRANSACTION_SNAPSHOT_ABI", 1)?;
    module.add("EMPTY_TRANSACTION_CARD_FIELDS_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::borrow_checkpoint_card_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::borrow_checkpoint_card_batch,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::borrow_turn_history_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::copy_player_checkpoint_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::copy_transaction_snapshot,
        module
    )?)?;
    module.add("CATALOG_READ_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::materialize_catalog_record,
        module
    )?)?;
    module.add_class::<python_read_copy::PreparedCatalogRecord>()?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::prepare_catalog_record,
        module
    )?)?;
    module.add("THAW_FROZEN_VALUE_ABI", 2)?;
    module.add("FREEZE_RULES_VALUE_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::is_exact_rules_json,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::freeze_rules_value,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::initialize_frozen_map,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::convert_builtin_action_json,
        module
    )?)?;
    module.add("ABILITY_FRAGMENT_ORDER_ABI", 3)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::canonical_ability_fragment_dicts,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::wire_declaration_predicate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::wire_declaration_restriction,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::is_source_controller_hand_size_attack_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::declaration_stat_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::compiled_fragment_dicts_without_scope,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::encode_ability_fragment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::decode_ability_fragment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::canonical_ability_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::canonical_static_component_parts,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::thaw_frozen_value,
        module
    )?)?;
    module.add("CANONICAL_WIRE_ABI", 1)?;
    module.add("CANONICAL_BYTES_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_json_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_frozen_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_semantic_handler_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_semantic_program_map,
        module
    )?)?;
    module.add_class::<python_semantic_snapshot::SemanticSnapshotProof>()?;
    module.add_function(wrap_pyfunction!(
        python_semantic_snapshot::prepare_semantic_snapshot_rows,
        module
    )?)?;
    module.add("CANONICAL_SEALED_ABI", 1)?;
    module.add("ACTIVATION_DESCRIPTOR_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_activation::collect_compiled_activated_abilities,
        module
    )?)?;
    module.add("RULES_DESCRIPTOR_CACHE_ABI", 1)?;
    module.add_class::<python_effect_shape::DecodedEffectShape>()?;
    module.add_function(wrap_pyfunction!(
        python_effect_shape::read_decoded_effect_shape,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effect_shape::contains_effect_shape,
        module
    )?)?;
    module.add("STATIC_COMPONENT_PRESENCE_ABI", 2)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::split_static_component_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::read_battlefield_static_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::annotation_planes_absent,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::static_component_program_present,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::plain_static_component_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::stock_static_catalog_is_empty,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::merge_compiled_fragment_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::merge_current_static_oracle_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::rules_descriptor_cache_key,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::activation_descriptor_key,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_cost_choice_wire::wire_activation_cost_choice,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::read_compiled_descriptor,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_sealed_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::pack_cached_sealed_journal_prefix,
        module
    )?)?;
    module.add("OBJECT_QUERY_ABI", 8)?;
    module.add("OBSERVER_INTEREST_ABI", 1)?;
    module.add("PROJECTION_DELTA_ABI", 1)?;
    module.add(
        "PROJECTION_PACKET_ABI",
        python_projection_delta::PROJECTION_PACKET_ABI,
    )?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::begin_projection_packet,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::collect_activity_cards,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::finalize_projection_packet,
        module
    )?)?;
    module.add("CAPABILITY_CLOSURE_ABI", 1)?;
    module.add_class::<capability_closure_py::CapabilityGraph>()?;
    module.add_class::<capability_closure_py::CapabilitySourceManifest>()?;
    module.add_function(wrap_pyfunction!(
        python_evidence::packed_evidence_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_deck::commander_inventory_legal,
        module
    )?)?;
    #[cfg(windows)]
    module.add_function(wrap_pyfunction!(
        python_deck::face_source_stamps_match,
        module
    )?)?;
    generated_intent_dispatch::install(module)?;
    module.add("PUBLIC_POWER_TOTALS_ABI", 3)?;
    module.add_function(wrap_pyfunction!(python::public_power_totals, module)?)?;
    module.add_function(wrap_pyfunction!(
        python_power_aggregate::greatest_power_positions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_power_aggregate::numeric_creature_positions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python::public_characteristic_reduce,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python::greatest_mana_value_positions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(python::public_seat_count_compare, module)?)?;
    module.add_function(wrap_pyfunction!(python::public_seat_counts, module)?)?;
    module.add_function(wrap_pyfunction!(
        python::count_characteristic_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(python::object_query_positions, module)?)?;
    module.add("AFFECTED_PERMANENTS_ABI", 1)?;
    module.add_function(wrap_pyfunction!(python::select_affected_positions, module)?)?;
    module.add_function(wrap_pyfunction!(python::object_query_count, module)?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::diff_projection,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::merge_projected_card_display,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::patch_projection,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::projected_oracle_prefixes,
        module
    )?)?;
    module.add_class::<object_query_py::ObjectTable>()?;
    module.add_class::<object_query_py::ObjectQueryPlan>()?;
    module.add_class::<python::ProgramInterest>()?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_json,
        module
    )?)?;
    module.add("CONTINUOUS_LAYERS_SCHEMA", _np_rules_native::continuous_layers::LAYER_SCHEMA)?;
    module.add(
        "CONTINUOUS_LAYER_OPERATIONS",
        _np_rules_native::continuous_layers::LAYER_OPERATIONS.to_vec(),
    )?;
    module.add_class::<python::LockedEffects>()?;
    module.add_class::<python_compiled_activation::CompiledActivationModels>()?;
    module.add_class::<continuous_layers_py::Vocabulary>()?;
    module.add_class::<continuous_layers_py::LayerProgram>()?;
    module.add_function(wrap_pyfunction!(layer_order_py::order_layer_effects, module)?)?;
    module.add_function(wrap_pyfunction!(
        control_layer::evaluate_controller_map,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::copy_characteristic_read,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::copy_characteristic_snapshot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::copy_characteristic_mapping_snapshot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::same_ordered_objects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::read_characteristic_in_frame,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::read_active_characteristic_frame,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(state_based_py::evaluate_state_based, module)?)?;
    module.add_function(wrap_pyfunction!(mana_search_py::select_mana_sources, module)?)?;
    module.add("ORDERED_FIXED_MANA_ABI", 1)?;
    module.add_function(wrap_pyfunction!(ordered_mana_py::ordered_fixed_mana, module)?)?;
    module.add_function(wrap_pyfunction!(python::validated_command_fields, module)?)?;
    module.add_function(wrap_pyfunction!(
        python::activation_end_combat_step_permitted,
        module
    )?)?;
    generated_rules_py::install(module)?;
    generated_wire_py::python::install(module)?;
    generated_decoders_py::python::install(module)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers_py::evaluate_layers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers_py::evaluate_cached_layers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers_py::evaluate_scoped_layers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers_py::scoped_layer_fragment_batch,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers_py::evaluate_layer_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_committed_tap::committed_tap_transition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        committed_damage_riders_py::committed_allocated_damage_recipients,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        harness_py::native_harness_price_kind,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        hybrid_warp_py::native_hybrid_warp_price,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        harness_py::native_infinity_end_step_blink_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        committed_damage_riders_py::committed_permanent_damage_totals,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        committed_damage_riders_py::committed_lethal_excess,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        linked_emblem_play_py::linked_emblem_play_authorized,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        paired_kicker_py::python::paired_kicker_extra_costs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_quantities_py::experience_stat_delta,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_quantities_py::experience_spell_qualifies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_discard_shortfall::greatest_committed_discard,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_discard_shortfall::discard_shortfall_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_wards_py::experience_ward_generic_price,
        module
    )?)?;
    module.add(
        "EFFECTIVE_CARD_CACHE_ABI",
        python_effective_card_cache_py::EFFECTIVE_CARD_CACHE_ABI,
    )?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_lookup,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_store,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_invalidate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_stats,
        module
    )?)?;
    Ok(())
}

mod python {
    use _np_rules_native::battlefield::{self, Plan, Row};
    use _np_rules_native::command;
    use _np_rules_native::locked_effects::LockedEffectIndex;
    use _np_rules_native::object_query::StaticQuery;
    use _np_rules_native::observer_interest::ObserverInterest;
    use crate::affected_permanents_py;
    use crate::object_query_py::{self, ObjectQueryPlan};
    use pyo3::prelude::*;
    use pyo3::types::{PyDict, PyInt, PyString, PyTuple, PyType};

    #[pyclass(frozen)]
    pub struct ProgramInterest(ObserverInterest);

    #[pymethods]
    impl ProgramInterest {
        #[new]
        fn new(oracles: Vec<String>) -> Self {
            Self(ObserverInterest::prepare(oracles))
        }

        fn contains(&self, oracle: &str) -> bool {
            self.0.contains(oracle)
        }
    }

    #[pyfunction]
    pub fn count_characteristic_matches(
        rows: Vec<(Row, bool)>,
        plans: Vec<(Plan, Option<bool>)>,
    ) -> usize {
        rows.iter()
            .filter(|(row, token)| {
                plans.iter().any(|(plan, required_token)| {
                    required_token.is_none_or(|expected| expected == *token)
                        && battlefield::matches(row, plan)
                })
            })
            .count()
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan=None, frozen_map_type=None))]
    pub fn public_power_totals<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: Option<PyRef<'_, ObjectQueryPlan>>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<(i64, usize)> {
        crate::python_power_aggregate::public_power_totals_from_rows(
            rows,
            row_type,
            plan.as_ref().map(|p| &p.0),
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, stat, reduction, min_value=None, frozen_map_type=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn public_characteristic_reduce<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        stat: u8,
        reduction: u8,
        min_value: Option<i64>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<i64> {
        crate::python_power_aggregate::public_characteristic_reduce_from_rows(
            rows,
            row_type,
            &plan.0,
            stat,
            reduction,
            min_value,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, frozen_map_type=None))]
    pub fn greatest_mana_value_positions<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<Vec<usize>> {
        crate::python_power_aggregate::greatest_mana_value_positions_from_rows(
            rows,
            row_type,
            &plan.0,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, controller, active_seats, cmp_mode, frozen_map_type=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn public_seat_count_compare<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        controller: &str,
        active_seats: &Bound<'py, PyTuple>,
        cmp_mode: u8,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<usize> {
        crate::python_power_aggregate::public_seat_count_compare_from_rows(
            rows,
            row_type,
            &plan.0,
            controller,
            active_seats,
            cmp_mode,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, seats, frozen_map_type=None))]
    pub fn public_seat_counts<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        seats: &Bound<'py, PyTuple>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<Vec<usize>> {
        crate::python_power_aggregate::public_seat_counts_from_rows(
            rows,
            row_type,
            &plan.0,
            seats,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, query, frozen_map_type=None))]
    pub fn object_query_positions<'py>(
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        query: PyRef<'_, ObjectQueryPlan>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<Vec<usize>> {
        object_query_py::query_positions_from_rows(rows, row_type, &query.0, frozen_map_type)
    }

    #[pyfunction]
    #[pyo3(signature = (
        rows,
        row_type,
        plan,
        actor,
        active_seats,
        apnap_order,
        controller_relation,
        target_controller,
        exclude_source,
        source_ref,
        mana_value_filter,
        missing_color,
        random_survivor,
        reached_seats,
        frozen_map_type=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    pub fn select_affected_positions<'py>(
        py: Python<'py>,
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        actor: &str,
        active_seats: &Bound<'py, PyTuple>,
        apnap_order: &Bound<'py, PyTuple>,
        controller_relation: u8,
        target_controller: Option<&str>,
        exclude_source: bool,
        source_ref: Option<&str>,
        mana_value_filter: Option<(u8, u64)>,
        missing_color: bool,
        random_survivor: Option<&str>,
        reached_seats: Option<&Bound<'py, PyTuple>>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> PyResult<Option<Vec<usize>>> {
        affected_permanents_py::select_affected_positions_from_rows(
            py,
            rows,
            row_type,
            &plan.0,
            actor,
            active_seats,
            apnap_order,
            controller_relation,
            target_controller,
            exclude_source,
            source_ref,
            mana_value_filter,
            missing_color,
            random_survivor,
            reached_seats,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plans, frozen_map_type=None))]
    pub fn object_query_count<'py>(
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        plans: &Bound<'py, PyTuple>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<usize> {
        let mut refs = Vec::with_capacity(plans.len());
        for item in plans.iter() {
            refs.push(item.extract::<PyRef<'_, ObjectQueryPlan>>().ok()?);
        }
        let queries: Vec<&StaticQuery> = refs.iter().map(|plan| &plan.0).collect();
        object_query_py::query_count_from_rows(rows, row_type, &queries, frozen_map_type)
    }

    #[pyfunction]
    pub fn activation_end_combat_step_permitted(phase: &str, step: &str) -> bool {
        _np_rules_native::priority::activation_end_combat_step_permitted(phase, step)
    }

    #[pyfunction]
    pub fn validated_command_fields<'py>(
        value: &Bound<'py, PyDict>,
    ) -> Option<(
        String,
        String,
        String,
        String,
        String,
        String,
        i64,
        Bound<'py, PyDict>,
    )> {
        if value.len() != command::FIELD_COUNT {
            return None;
        }
        let field = |name: &str| -> Option<String> {
            let field = value.get_item(name).ok()??;
            field
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)
        };
        let version = field("protocol_version")?;
        let id = field("command_id")?;
        let game = field("game_id")?;
        let decision = field("decision_id")?;
        let action = field("action_id")?;
        let capability = field("capability")?;
        let revision = value.get_item("expected_view_revision").ok()??;
        let revision = revision.cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let choices = value
            .get_item("choices")
            .ok()??
            .cast_into_exact::<PyDict>()
            .ok()?;
        if version != command::VERSION
            || revision < 0
            || !command::command_id_is_valid(&id)
            || !command::wire_string_is_valid(&game, command::GAME_ID)
            || !command::wire_string_is_valid(&decision, command::DECISION_ID)
            || !command::wire_string_is_valid(&action, command::ACTION_ID)
            || !command::wire_string_is_valid(&capability, command::CAPABILITY)
        {
            return None;
        }
        Some((
            version, game, id, decision, action, capability, revision, choices,
        ))
    }

    #[pyclass(frozen)]
    pub struct LockedEffects(LockedEffectIndex);

    #[pymethods]
    impl LockedEffects {
        #[new]
        fn new(effects: Vec<Vec<(String, String)>>) -> Self {
            Self(LockedEffectIndex::prepare(effects))
        }

        fn lookup(&self, object_id: &str, incarnation: &str) -> Vec<usize> {
            self.0.lookup(object_id, incarnation).to_vec()
        }

        #[pyo3(signature = (effects, object_id, incarnation, effect_type, duration_slots, copy_layer=None))]
        fn lookup_with_stock_duration_slots<'py>(
            &self,
            effects: &Bound<'py, PyTuple>,
            object_id: &Bound<'py, PyString>,
            incarnation: &Bound<'py, PyString>,
            effect_type: &Bound<'py, PyType>,
            duration_slots: &Bound<'py, PyTuple>,
            copy_layer: Option<&Bound<'py, PyAny>>,
        ) -> PyResult<Option<Bound<'py, PyTuple>>> {
            let (Ok(object_id), Ok(incarnation)) = (object_id.to_str(), incarnation.to_str())
            else {
                return Ok(None);
            };
            let positions = self.0.lookup(object_id, incarnation);
            let py = effects.py();
            if positions.is_empty() {
                return Ok(Some(PyTuple::empty(py)));
            }
            if !effect_type.is_exact_instance_of::<PyType>() || duration_slots.len() != 2 {
                return Ok(None);
            }
            let bases = effect_type.bases();
            if bases.len() != 1 || !bases.get_item(0)?.is(&py.get_type::<PyAny>()) {
                return Ok(None);
            }
            let namespace = effect_type.getattr(pyo3::intern!(py, "__dict__"))?;
            let source_slot = duration_slots.get_item(0)?;
            let attachment_slot = duration_slots.get_item(1)?;
            if namespace.contains(pyo3::intern!(py, "__getattribute__"))?
                || namespace.contains(pyo3::intern!(py, "__getattr__"))?
                || !namespace
                    .get_item(pyo3::intern!(py, "duration_source"))
                    .is_ok_and(|member| member.is(&source_slot))
                || !namespace
                    .get_item(pyo3::intern!(py, "attachment_duration"))
                    .is_ok_and(|member| member.is(&attachment_slot))
            {
                return Ok(None);
            }
            let mut selected = Vec::with_capacity(positions.len());
            for &position in positions {
                let effect = effects.get_item(position)?;
                if !effect.get_type().is(effect_type)
                    || !effect
                        .getattr(pyo3::intern!(py, "duration_source"))?
                        .is_none()
                    || !effect
                        .getattr(pyo3::intern!(py, "attachment_duration"))?
                        .is_none()
                {
                    return Ok(None);
                }
                selected.push(effect);
            }
            if let Some(copy_layer) = copy_layer {
                // Run comparisons only after all duration slots are proven inert.
                let mut copies = Vec::new();
                for effect in selected {
                    if effect.getattr(pyo3::intern!(py, "layer"))?.eq(copy_layer)? {
                        copies.push(effect);
                    }
                }
                selected = copies;
            }
            PyTuple::new(py, selected).map(Some)
        }
    }

}
