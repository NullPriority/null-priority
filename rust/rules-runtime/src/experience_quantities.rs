//! Closed arithmetic for effects that scale with a player's experience.

pub fn experience_stat_delta(
    experience: i64,
    power_weight: i8,
    toughness_weight: i8,
) -> Option<(i64, i64)> {
    if experience < 0 || !matches!((power_weight, toughness_weight), (1, 1) | (1, 0)) {
        return None;
    }
    Some((experience, experience * i64::from(toughness_weight)))
}

pub fn experience_spell_qualifies(mana_value: f64, experience: i64) -> Option<bool> {
    if !mana_value.is_finite() || mana_value < 0.0 || experience < 0 {
        return None;
    }
    let integral = mana_value.floor() as i128;
    let count = i128::from(experience);
    Some(integral > count || integral == count && mana_value.fract() > 0.0)
}

#[cfg(feature = "python")]
pub mod python {
    #[pyo3::pyfunction]
    pub fn experience_stat_delta(
        experience: i64,
        power_weight: i8,
        toughness_weight: i8,
    ) -> Option<(i64, i64)> {
        super::experience_stat_delta(experience, power_weight, toughness_weight)
    }

    #[pyo3::pyfunction]
    pub fn experience_spell_qualifies(mana_value: f64, experience: i64) -> Option<bool> {
        super::experience_spell_qualifies(mana_value, experience)
    }
}

#[cfg(test)]
mod tests {
    use super::{experience_spell_qualifies as qualifies, experience_stat_delta as delta};

    #[test]
    fn attaches_only_the_reviewed_positive_stats_to_the_exact_amount() {
        assert_eq!(delta(3, 1, 1), Some((3, 3)));
        assert_eq!(delta(3, 1, 0), Some((3, 0)));
        assert_eq!(delta(0, 1, 1), Some((0, 0)));
        assert_eq!(delta(i64::MAX, 1, 1), Some((i64::MAX, i64::MAX)));
        assert_eq!(delta(-1, 1, 1), None);
        assert_eq!(delta(3, 2, 1), None);
        assert_eq!(delta(3, 0, 1), None);
    }

    #[test]
    fn spell_value_must_be_strictly_greater_than_current_experience() {
        assert_eq!(qualifies(3.0, 3), Some(false));
        assert_eq!(qualifies(3.5, 3), Some(true));
        assert_eq!(qualifies(7.0, 3), Some(true));
        assert_eq!(
            qualifies(9_007_199_254_740_992.0, 9_007_199_254_740_993),
            Some(false)
        );
        assert_eq!(qualifies(f64::NAN, 0), None);
        assert_eq!(qualifies(0.0, -1), None);
    }
}
