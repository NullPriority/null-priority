//! Scoped match and strict mana-value ceiling for a once-per-turn chosen return.

pub(crate) fn matches_return(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
        "Whenever you sacrifice a creature, you may return target creature card with lesser ",
        "mana value from your graveyard to the battlefield tapped. Do this only once each turn.",
    ))
}

pub(crate) fn ceiling(mana_value: f64) -> Option<f64> {
    if !mana_value.is_finite() || mana_value < 0.0 {
        return None;
    }
    Some(mana_value.next_down())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn threshold_strictly_excludes_zero_and_equal_values() {
        assert_eq!(ceiling(0.0), Some(0.0_f64.next_down()));
        assert_eq!(ceiling(2.0), Some(2.0_f64.next_down()));
        assert_eq!(ceiling(2.5), Some(2.5_f64.next_down()));
        assert_eq!(ceiling(f64::INFINITY), None);
    }
}
