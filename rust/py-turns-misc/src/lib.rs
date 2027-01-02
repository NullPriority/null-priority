//! Extracted `np-py-turns-misc` PyO3 binding crate from `np-python`.

#![allow(unused_imports)]

use pyo3::prelude::*;

mod activated_companion;
mod activation_restriction_text;
mod announced_creature_sacrifice_py;
mod c10_port_c;
mod c9_reveal_partition;
mod chosen_name_land_grant_py;
mod chosen_type_result_grammar;
mod commander_entry_counter_riders_py;
mod commander_spend_scry_py;
mod controlled_connive_trigger;
mod end_step_counter_reward;
mod enduring_story;
mod entrant_counter_branch;
mod entry_opponents_destroy_reflexive;
mod ertai_entry_modes;
mod fixed_damage_life_sequences_py;
mod fixed_effect_clause_sequences;
mod florian_top_selection;
mod hybrid_warp_py;
mod impulse_access_templates;
mod legendary_play_draw_life;
mod level_up;
mod library_search_permission;
mod linked_emblem_play_py;
mod mythos_keep_types;
mod named_counter_activation_x_py;
mod narset_loyalty;
mod navigator_search_py;
mod ordered_upkeep_power_results;
mod own_turn_life_loss_replacement;
mod paired_counter_sets;
mod paired_kicker_py;
mod paired_land_search_py;
mod planar_vote_py;
mod python_activation_restriction_text;
mod python_c10_bounty;
mod python_c10_defensive;
mod python_c10_neyith;
mod python_c10_port_a;
mod python_c10_zack;
mod python_discard_shortfall;
mod python_impulse_access_templates;
mod python_legendary_hand_reveal;
mod python_legendary_play_draw_life;
mod python_own_turn_life_loss_replacement;
mod python_paired_counter_sets;
mod python_recruit_rules;
mod python_selected_draw_life_rules;
mod recruit_rules;
mod same_turn_occurrence_draw;
mod selected_draw_life_rules;
mod stun_removal_permission_py;
mod tap_mill_turn_play_grammar;
mod three_subtype_library;
mod time_travel_py;
mod turn_retained_color_py;
mod tyvar_elf;
mod ultimatum_search;

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(navigator_search_py::python::rank, module)?)?;
    module.add_function(wrap_pyfunction!(
        python_impulse_access_templates::native_opponent_top_three_next_turn_text,
        module
    )?)?;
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
    library_search_permission::register(module)?;
    end_step_counter_reward::register(module)?;
    same_turn_occurrence_draw::register(module)?;
    chosen_type_result_grammar::register(module)?;
    entrant_counter_branch::register(module)?;
    ordered_upkeep_power_results::register(module)?;
    tap_mill_turn_play_grammar::register(module)?;
    entry_opponents_destroy_reflexive::register(module)?;
    paired_land_search_py::register(module)?;
    three_subtype_library::register(module)?;
    enduring_story::register(module)?;
    activated_companion::register(module)?;
    level_up::register(module)?;
    florian_top_selection::register(module)?;
    mythos_keep_types::register(module)?;
    ertai_entry_modes::register(module)?;
    narset_loyalty::register(module)?;
    ultimatum_search::register(module)?;
    controlled_connive_trigger::register(module)?;
    tyvar_elf::register(module)?;
    planar_vote_py::register(module)?;
    c9_reveal_partition::register(module)?;
    python_c10_port_a::register(module)?;
    c10_port_c::register(module)?;
    module.add_class::<python_c10_bounty::C10Bounty>()?;
    module.add_class::<python_c10_defensive::C10Defensive>()?;
    module.add_class::<python_c10_neyith::C10Neyith>()?;
    module.add_class::<python_c10_zack::C10Zack>()?;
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
    python_recruit_rules::register(module)?;
    announced_creature_sacrifice_py::register(module)?;
    time_travel_py::register(module)?;
    turn_retained_color_py::register(module)?;
    python_activation_restriction_text::register(module)?;
    module.add_function(wrap_pyfunction!(
        fixed_damage_life_sequences_py::split_fixed_damage_life_clauses,
        module
    )?)?;
    python_paired_counter_sets::register(module)?;
    python_selected_draw_life_rules::register(module)?;
    python_legendary_play_draw_life::register(module)?;
    python_own_turn_life_loss_replacement::register(module)?;
    stun_removal_permission_py::register(module)?;
    python_legendary_hand_reveal::register(module)?;
    module.add_function(wrap_pyfunction!(
        hybrid_warp_py::native_hybrid_warp_price,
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
        python_discard_shortfall::greatest_committed_discard,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_discard_shortfall::discard_shortfall_count,
        module
    )?)?;
    Ok(())
}
