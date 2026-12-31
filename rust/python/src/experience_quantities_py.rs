use pyo3::prelude::*;

#[pyfunction]
pub fn experience_stat_delta(
    experience: i64,
    power_weight: i8,
    toughness_weight: i8,
) -> Option<(i64, i64)> {
    _np_rules_native::experience_quantities::experience_stat_delta(
        experience,
        power_weight,
        toughness_weight,
    )
}

#[pyfunction]
pub fn experience_spell_qualifies(mana_value: f64, experience: i64) -> Option<bool> {
    _np_rules_native::experience_quantities::experience_spell_qualifies(mana_value, experience)
}
