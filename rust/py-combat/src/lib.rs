use pyo3::prelude::*;

pub mod affected_permanents_py;
pub mod affected_player_damage_multiplier;
pub mod attacker_cadet;
pub mod combat_cast_window_py;
pub mod combat_source_power_subtype;
pub mod committed_creature_combat_life;
pub mod committed_damage_riders_py;
pub mod equipped_attacker_power_damage;
pub mod equipped_damage_window;
pub mod exiled_power;
pub mod experience_quantities_py;
pub mod experience_wards_py;
pub mod first_equipped_combat_phase;
pub mod live_battlefield_count_grammar;
pub mod main_phase_attack_untap;
pub mod monarch_combat_creatures;
pub mod noncombat_opponent_damage_draw;
pub mod object_query_py;
pub mod opponent_block_control;
pub mod opponents_attacked_py;
pub mod other_attacker_power_py;
pub mod own_combat_free_cast;
pub mod owner_bottom_batch_py;
pub mod poison_private_exile;
pub mod python_affected_player_damage_multiplier;
pub mod python_combat_recipient_goad;
pub mod python_damage_event_bindings;
pub mod python_first_combat_outcomes;
pub mod python_first_tap_untap;
pub mod python_fixed_stat_multiplier;
pub mod python_main_phase_attack_untap;
pub mod python_noncombat_opponent_damage_draw;
pub mod python_opponent_damage_target;
pub mod python_own_combat_free_cast;
pub mod python_power_aggregate;
pub mod python_receiver_union_queries;
pub mod python_relative_power_rules;
pub mod python_ring_legendary_color_search;
pub mod python_source_attack_power_stats;
pub mod python_source_power_legendary_search;
pub mod python_source_qualified_damage_double;
pub mod python_stat_untap_templates;
pub mod receiver_union_queries;
pub mod ring_legendary_color_search;
pub mod saga_combat_loss_grant;
pub mod saga_lore_reward;
pub mod source_attack_power_stats;
pub mod source_counter_damage_quantity;
pub mod source_power_legendary_search;
pub mod stat_untap_templates;
pub mod ward_waterbend;

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(exiled_power::exiled_power_by_controller, module)?)?;
    equipped_damage_window::register(module)?;
    source_counter_damage_quantity::register(module)?;
    committed_creature_combat_life::register(module)?;
    equipped_attacker_power_damage::register(module)?;
    first_equipped_combat_phase::register(module)?;
    live_battlefield_count_grammar::register(module)?;
    saga_combat_loss_grant::register(module)?;
    saga_lore_reward::register(module)?;
    combat_source_power_subtype::register(module)?;
    other_attacker_power_py::register(module)?;
    poison_private_exile::register(module)?;
    ward_waterbend::register(module)?;
    opponent_block_control::register(module)?;
    monarch_combat_creatures::register(module)?;
    attacker_cadet::register(module)?;
    module.add_class::<python_damage_event_bindings::DamageEventBindings>()?;
    module.add_class::<python_source_qualified_damage_double::SourceQualifiedDamageDouble>()?;
    module.add_class::<python_combat_recipient_goad::CombatRecipientGoad>()?;
    module.add_class::<python_relative_power_rules::RelativePowerRules>()?;
    module.add_class::<python_opponent_damage_target::OpponentDamageTarget>()?;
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
    python_stat_untap_templates::register(module)?;
    combat_cast_window_py::register(module)?;
    owner_bottom_batch_py::register(module)?;
    opponents_attacked_py::register(module)?;
    python_source_attack_power_stats::register(module)?;
    python_main_phase_attack_untap::register(module)?;
    python_affected_player_damage_multiplier::register(module)?;
    python_ring_legendary_color_search::register(module)?;
    python_noncombat_opponent_damage_draw::register(module)?;
    python_own_combat_free_cast::register(module)?;
    python_source_power_legendary_search::register(module)?;
    python_fixed_stat_multiplier::register(module)?;
    python_first_tap_untap::register(module)?;
    python_first_combat_outcomes::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_power_aggregate::greatest_power_positions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_power_aggregate::numeric_creature_positions,
        module
    )?)?;
    module.add_class::<object_query_py::ObjectTable>()?;
    module.add_class::<object_query_py::ObjectQueryPlan>()?;
    module.add_function(wrap_pyfunction!(
        committed_damage_riders_py::committed_allocated_damage_recipients,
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
        experience_quantities_py::experience_stat_delta,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_quantities_py::experience_spell_qualifies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_wards_py::experience_ward_generic_price,
        module
    )?)?;
    Ok(())
}
