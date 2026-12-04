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
}

#[cfg(test)]
mod tests {
    use super::experience_stat_delta as delta;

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
}
