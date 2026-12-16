#[cfg(feature = "python")]
use pyo3::exceptions::PyValueError;
#[cfg(feature = "python")]
use pyo3::prelude::*;

#[cfg_attr(feature = "python", pyfunction)]
fn retained_power_total(powers: Vec<i64>) -> Option<u64> {
    let total: i128 = powers.into_iter().map(i128::from).sum();
    u64::try_from(total.max(0)).ok()
}

#[derive(Clone, Copy)]
enum Production {
    Attack,
    TurnFaceUp,
    CombatDamage,
    AttackingPower,
}

impl Production {
    fn amount(self, committed: Option<u64>) -> Option<u64> {
        match (self, committed) {
            (Self::Attack, None) => Some(1),
            (Self::AttackingPower, Some(n)) => Some(n),
            (Self::TurnFaceUp, None) => Some(2),
            (Self::CombatDamage, Some(n)) if n > 0 => Some(n),
            _ => None,
        }
    }
}

#[cfg(feature = "python")]
#[pyfunction]
#[pyo3(signature = (mode, committed=None))]
fn turn_retained_color(mode: &str, committed: Option<u64>) -> PyResult<u64> {
    let production = match mode {
        "attack" => Production::Attack,
        "attacking_power" => Production::AttackingPower,
        "face_up" => Production::TurnFaceUp,
        "combat_damage" => Production::CombatDamage,
        _ => return Err(PyValueError::new_err("Unknown retained color source")),
    };
    production
        .amount(committed)
        .ok_or_else(|| PyValueError::new_err("Wrong committed quantity for retained mana"))
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(retained_power_total, module)?)?;
    module.add_function(wrap_pyfunction!(turn_retained_color, module)?)
}

#[cfg(test)]
mod tests {
    use super::Production::*;

    #[test]
    fn retain_kernel() {
        assert_eq!(super::retained_power_total(vec![6, -2]), Some(4));
        assert_eq!(super::retained_power_total(vec![-3]), Some(0));
        assert_eq!(AttackingPower.amount(Some(0)), Some(0));
        assert_eq!(Attack.amount(None), Some(1));
        assert_eq!(TurnFaceUp.amount(None), Some(2));
        assert_eq!(CombatDamage.amount(Some(17)), Some(17));
        assert_eq!(CombatDamage.amount(None), None);
        assert_eq!(CombatDamage.amount(Some(0)), None);
        assert_eq!(Attack.amount(Some(1)), None);
        assert_eq!(TurnFaceUp.amount(Some(2)), None);
    }
}
