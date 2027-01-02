//! Extracted costs, mana, and payment PyO3 bindings (`np-py-costs`).

#![recursion_limit = "256"]

use pyo3::prelude::*;

mod c10_turn_history;
mod convoke_py;
mod convoked_connive;
mod counter_power_tax;
mod eminence_sphinx_cost;
mod land_entry_damage_mana;
mod land_mana_replacement;
mod mana_search_py;
mod mana_source_counter_result;
mod named_three_mana_token;
mod ordered_mana_py;
mod own_turn_life_price;
mod plot_cost_reduction;
mod protected_target_tax;
mod public_board_mana;
mod python_activation_price_compiler;
mod python_activation_price_models;
mod python_affected_sacrifice_alternative;
mod python_committed_tap;
mod python_convoked_connive;
mod python_cost_choice_wire;
mod python_counter_power_tax;
mod python_fixed_effect_payment_contracts;
mod python_fixed_effect_payment_spec;
mod python_fixed_payment_choices;
mod python_fixed_payment_shapes;
mod python_mana_pricing;
mod python_mana_solver;
mod python_mana_value_exile;
mod python_miracle_x;
mod python_opponent_event_mana_payment;
mod python_paid_sacrifice_amounts;
mod python_plot_cost_reduction;
mod python_room_unlock;
mod python_unit_mana;
mod storage_mana_py;
mod target_mana_value_tokens;
mod targeted_greatest_mana;
mod triggered_mana_variants_py;

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    mana_source_counter_result::register(module)?;
    module.add_function(wrap_pyfunction!(storage_mana_py::storage_split, module)?)?;
    land_entry_damage_mana::register(module)?;
    land_mana_replacement::register(module)?;
    protected_target_tax::register(module)?;
    target_mana_value_tokens::register(module)?;
    named_three_mana_token::register(module)?;
    targeted_greatest_mana::register(module)?;
    own_turn_life_price::register(module)?;
    python_mana_value_exile::register(module)?;
    eminence_sphinx_cost::register(module)?;
    c10_turn_history::register(module)?;
    module.add_function(wrap_pyfunction!(convoke_py::convoke_remainders, module)?)?;
    module.add_class::<convoke_py::ConvokeSearch>()?;
    module.add_function(wrap_pyfunction!(convoke_py::convoke_search, module)?)?;
    python_mana_solver::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::select_unit_mana_sources,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::unrestricted_snow_payment,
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
    module.add_class::<python_paid_sacrifice_amounts::PaidSacrificeAmountCompiler>()?;
    module.add_class::<python_affected_sacrifice_alternative::AffectedSacrificeAlternative>()?;
    module.add_class::<python_opponent_event_mana_payment::OpponentEventManaPayment>()?;
    module.add_class::<python_fixed_effect_payment_contracts::FixedEffectPaymentContracts>()?;
    module.add_class::<python_fixed_effect_payment_spec::FixedEffectPaymentModel>()?;
    module.add_class::<python_fixed_payment_shapes::FixedPaymentShapes>()?;
    module.add_class::<python_fixed_payment_choices::FixedPaymentChoice>()?;
    module.add_class::<python_activation_price_compiler::ActivationPriceCompiler>()?;
    module.add_class::<python_activation_price_models::ActivationPriceModels>()?;
    module.add_class::<python_room_unlock::RoomUnlock>()?;
    python_miracle_x::register(module)?;
    python_plot_cost_reduction::register(module)?;
    python_counter_power_tax::register(module)?;
    python_convoked_connive::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_cost_choice_wire::wire_activation_cost_choice,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(mana_search_py::select_mana_sources, module)?)?;
    module.add_function(wrap_pyfunction!(ordered_mana_py::ordered_fixed_mana, module)?)?;
    module.add_function(wrap_pyfunction!(
        python_committed_tap::committed_tap_transition,
        module
    )?)?;
    Ok(())
}
