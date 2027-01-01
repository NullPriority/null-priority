//! Variable generic payment and original target shares for a reflexive trigger.
//! The caller handles mana availability, target legality and target uniqueness.

#[derive(Debug, PartialEq, Eq)]
pub struct CounterPayment {
    pub generic: u32,
    pub counters: u32,
}

pub fn counter_payment(x: u32, symbols: u32) -> Option<CounterPayment> {
    if symbols == 0 {
        return None;
    }
    Some(CounterPayment {
        generic: x.checked_mul(symbols)?,
        counters: x,
    })
}

/// Use at announcement (all slots live) and again after revalidation.
/// A missing slot consumes its original share without receiving counters.
pub fn counter_slots(total: u32, shares: &[u32], live: &[bool]) -> Option<Vec<Option<u32>>> {
    if shares.len() != live.len() || shares.contains(&0) {
        return None;
    }
    if shares.iter().copied().try_fold(0u32, u32::checked_add)? != total {
        return None;
    }
    Some(
        shares
            .iter()
            .zip(live)
            .map(|(&amount, &legal)| legal.then_some(amount))
            .collect(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repeated_x_charges_twice_and_preserves_original_shares() {
        let paid = counter_payment(5, 2).unwrap();
        assert_eq!(paid.generic, 10);
        assert_eq!(
            counter_slots(paid.counters, &[1, 3, 1], &[true, false, true]),
            Some(vec![Some(1), None, Some(1)])
        );
        assert_eq!(counter_slots(0, &[], &[]), Some(vec![]));
    }

    #[test]
    fn rejects_zero_shares_wrong_totals_missing_slots_and_overflow() {
        assert_eq!(counter_slots(2, &[2, 0], &[true, true]), None);
        assert_eq!(counter_slots(3, &[2], &[true]), None);
        assert_eq!(counter_slots(1, &[1], &[]), None);
        assert_eq!(counter_slots(0, &[u32::MAX, 1], &[true, true]), None);
        assert_eq!(counter_payment(u32::MAX, 2), None);
        assert_eq!(counter_payment(2, 0), None);
    }
}
