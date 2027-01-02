//! PyO3 bindings for spell casting, stack control, counter, and reveal rules.

use pyo3::prelude::*;

mod cast_amass;
mod cast_locked_quantity_py;
mod cast_origin_conditions;
mod cast_spell_color_counters;
mod coin_stack_control;
mod command_storm_grant;
mod controller_counter_attack_amount;
mod first_cast_cascade;
mod first_cast_reveal;
mod mixed_stack_counter_target;
mod opponent_land_prefix;
mod opponent_power_treasure;
mod opponent_total_free_cast;
mod procedure_variants;
mod python_cast_amass;
mod python_cast_spell_color_counters;
mod python_coin_stack_control;
mod python_color_cast_land_counter;
mod python_command_storm_grant;
mod python_counter_paid_wizard;
mod python_first_cast_cascade;
mod python_opponent_land_counter;
mod python_opponent_land_prefix;
mod python_scoped_committed_mill;
mod python_treasure_cast_results;
mod qualified_zone_event_bindings;
mod revealed_land_hand_py;
mod revealed_land_or_draw;
mod source_counter_cast_py;
mod source_threshold_cast_counter;
mod terminal_spell_move;
mod treasure_cast_results;
mod type_cast_grant_py;

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    source_counter_cast_py::register(module)?;
    source_threshold_cast_counter::register(module)?;
    qualified_zone_event_bindings::register(module)?;
    terminal_spell_move::register(module)?;
    procedure_variants::register(module)?;
    cast_origin_conditions::register(module)?;
    cast_locked_quantity_py::register(module)?;
    controller_counter_attack_amount::register(module)?;
    revealed_land_hand_py::register(module)?;
    opponent_total_free_cast::register(module)?;
    first_cast_reveal::register(module)?;
    opponent_power_treasure::register(module)?;
    python_color_cast_land_counter::register(module)?;
    revealed_land_or_draw::register(module)?;
    mixed_stack_counter_target::register(module)?;
    module.add_class::<python_scoped_committed_mill::ScopedCommittedMill>()?;
    module.add_class::<python_counter_paid_wizard::CounterPaidWizard>()?;
    module.add_function(wrap_pyfunction!(
        python_counter_paid_wizard::next_main_colorless_mana,
        module
    )?)?;
    python_treasure_cast_results::register(module)?;
    type_cast_grant_py::register(module)?;
    python_cast_amass::register(module)?;
    python_command_storm_grant::register(module)?;
    python_cast_spell_color_counters::register(module)?;
    python_opponent_land_prefix::register(module)?;
    python_opponent_land_counter::register(module)?;
    python_first_cast_cascade::register(module)?;
    python_coin_stack_control::register(module)?;
    Ok(())
}
