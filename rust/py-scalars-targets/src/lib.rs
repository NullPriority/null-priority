//! Extracted PyO3 binding crate (`np-py-scalars-targets`).

use pyo3::prelude::*;

mod event_player_draw_templates;
mod python_event_player_choice_compiler;
mod python_event_player_draw_templates;
mod python_event_player_targets;
mod python_outcome_templates;
mod python_per_player_target_sets;
mod python_scalar_amount_model;
mod python_scalar_amount_runtime;
mod python_scalar_effect_amounts;
mod python_target_player_sequences;
mod target_matching_py;
mod target_player_sequences;

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        python_target_player_sequences::fixed_clause_mechanics,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        target_matching_py::target_assignment_feasible,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        target_matching_py::target_assignments_feasible,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        target_matching_py::same_controller_target_pair,
        module
    )?)?;
    module.add_class::<python_per_player_target_sets::PerPlayerTargetCompiler>()?;
    module.add_class::<python_scalar_effect_amounts::ScalarEffectAmountCompiler>()?;
    module.add_class::<python_scalar_amount_model::ScalarAmountDescriptor>()?;
    module.add_class::<python_scalar_amount_runtime::ScalarAmountRuntime>()?;
    module.add_class::<python_event_player_choice_compiler::EventPlayerChoiceCompiler>()?;
    module.add_class::<python_event_player_targets::EventPlayerTargets>()?;
    module.add_class::<python_outcome_templates::OutcomeTemplates>()?;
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
    python_event_player_draw_templates::register(module)?;
    Ok(())
}
