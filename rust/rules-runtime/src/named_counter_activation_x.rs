//! Bound an announced non-mana X to the named counters on the source.

pub fn named_counter_activation_x(available: u64, requested: Option<u64>) -> Option<u64> {
    let amount = requested.unwrap_or(available);
    (amount <= available).then_some(amount)
}

#[cfg(feature = "python")]
pub mod python {
    #[pyo3::pyfunction(signature = (available, requested=None))]
    pub fn named_counter_activation_x(available: u64, requested: Option<u64>) -> Option<u64> {
        super::named_counter_activation_x(available, requested)
    }
}

#[cfg(test)]
mod tests {
    use super::named_counter_activation_x as amount;

    #[test]
    fn zero_exact_and_maximum_are_available_but_overpayment_is_not() {
        assert_eq!(amount(0, Some(0)), Some(0));
        assert_eq!(amount(0, Some(1)), None);
        assert_eq!(amount(3, Some(2)), Some(2));
        assert_eq!(amount(3, Some(3)), Some(3));
        assert_eq!(amount(3, Some(4)), None);
        assert_eq!(amount(3, None), Some(3));
        assert_eq!(amount(u64::MAX, None), Some(u64::MAX));
    }
}
