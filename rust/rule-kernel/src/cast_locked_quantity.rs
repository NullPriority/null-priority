//! Versioned receipt for a public quantity locked when an original spell is cast.

pub const AMOUNT_FIELD: &str = "cast_locked_public_amount";
pub const COPY_FIELD: &str = "cast_locked_amount_copy_lineage";
pub const EFFECT_FIELD: &str = "cast_locked_amount_result";
pub const TEMPLATE: &str = "cast-locked-public-draw-life-v1";

pub fn cast_mana_shortfall(value: u64, paid: u64, own_cast: bool) -> Option<u64> {
    own_cast
        .then(|| value.saturating_sub(paid))
        .filter(|n| *n > 0)
}

pub fn gains_from_actual_exile(kind: &str, origin: &str, positive: bool) -> bool {
    kind == "spell" && origin == "exile" && positive
}

#[cfg(test)]
mod tests {
    use super::gains_from_actual_exile;

    #[test]
    fn only_positive_controlled_cast_shortfalls_trigger() {
        use super::cast_mana_shortfall;
        assert_eq!(cast_mana_shortfall(5, 2, true), Some(3));
        assert_eq!(cast_mana_shortfall(5, 0, true), Some(5));
        assert_eq!(cast_mana_shortfall(5, 5, true), None);
        assert_eq!(cast_mana_shortfall(5, 6, true), None);
        assert_eq!(cast_mana_shortfall(5, 2, false), None);
    }

    #[test]
    fn an_inherited_amount_never_turns_a_copy_into_an_exile_cast() {
        assert!(gains_from_actual_exile("spell", "exile", true));
        assert!(!gains_from_actual_exile("spell_copy", "exile", true));
        assert!(!gains_from_actual_exile("spell", "hand", true));
        assert!(!gains_from_actual_exile("spell", "exile", false));
    }
}
