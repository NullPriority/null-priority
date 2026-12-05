//! Find the first legal activation order for a flat pool and fixed outputs.
use std::collections::HashSet;

use crate::mana_search::{ManaPaymentBundles, Pool};

pub(crate) const SOURCE_LIMIT: usize = 96;
const VISIT_LIMIT: usize = 250_000;
pub type OrderedStep = (usize, usize, Pool);

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct FundingMode {
    pub gain: Pool,
    pub price: Option<(Pool, i64)>,
}

struct Search<'a> {
    groups: &'a [Vec<FundingMode>],
    capacities: Vec<Pool>,
    fixed_with_reserve: Pool,
    generic: i64,
    failed: HashSet<(u128, Pool)>,
    visits: usize,
}

impl Search<'_> {
    fn payable(&self, pool: Pool) -> bool {
        let mut surplus = 0i128;
        for (available, required) in pool.into_iter().zip(self.fixed_with_reserve) {
            if available < required {
                return false;
            }
            surplus += i128::from(available - required);
        }
        surplus >= i128::from(self.generic)
    }

    fn visit(
        &mut self,
        remaining: u128,
        pool: Pool,
        steps: &mut Vec<OrderedStep>,
    ) -> Option<Option<Pool>> {
        self.visits += 1;
        if self.visits > VISIT_LIMIT {
            return None;
        }
        if self.payable(pool) {
            return Some(Some(pool));
        }
        let key = (remaining, pool);
        if self.failed.contains(&key) {
            return Some(None);
        }
        let mut optimistic = pool;
        for (index, capacity) in self.capacities.iter().enumerate() {
            if remaining & (1u128 << index) != 0 {
                for (amount, gain) in optimistic.iter_mut().zip(capacity) {
                    *amount = amount.checked_add(*gain)?;
                }
            }
        }
        if self.payable(optimistic) {
            let groups = self.groups;
            for (index, modes) in groups.iter().enumerate() {
                let bit = 1u128 << index;
                if remaining & bit == 0 {
                    continue;
                }
                for (mode_index, mode) in modes.iter().enumerate() {
                    let (fixed_price, generic_price) = mode.price.unwrap_or(([0; 6], 0));
                    for payment in ManaPaymentBundles::new(pool, fixed_price, generic_price) {
                        let mut next = pool;
                        for color in 0..6 {
                            next[color] =
                                (pool[color] - payment[color]).checked_add(mode.gain[color])?;
                        }
                        steps.push((index, mode_index, payment));
                        if let Some(final_pool) = self.visit(remaining ^ bit, next, steps)? {
                            return Some(Some(final_pool));
                        }
                        steps.pop();
                    }
                }
            }
        }
        self.failed.insert(key);
        Some(None)
    }
}

pub fn ordered_unrestricted(
    groups: &[Vec<FundingMode>],
    initial: Pool,
    fixed: Pool,
    generic: i64,
    reserve: Pool,
) -> Option<(bool, Vec<OrderedStep>, Pool)> {
    ordered_unrestricted_excluding(groups, initial, fixed, generic, reserve, 0)
}

pub(crate) fn ordered_unrestricted_excluding(
    groups: &[Vec<FundingMode>],
    initial: Pool,
    fixed: Pool,
    generic: i64,
    reserve: Pool,
    excluded: u128,
) -> Option<(bool, Vec<OrderedStep>, Pool)> {
    if groups.len() > SOURCE_LIMIT
        || generic < 0
        || initial
            .into_iter()
            .chain(fixed)
            .chain(reserve)
            .any(|amount| amount < 0)
        || groups.iter().flatten().any(|mode| {
            mode.gain.iter().any(|&amount| amount < 0)
                || mode.price.is_some_and(|(colors, generic)| {
                    generic < 0 || colors.iter().any(|&amount| amount < 0)
                })
        })
    {
        return None;
    }
    let mut fixed_with_reserve = fixed;
    for (required, additional) in fixed_with_reserve.iter_mut().zip(reserve) {
        *required = required.checked_add(additional)?;
    }
    let capacities = groups
        .iter()
        .map(|modes| {
            std::array::from_fn(|color| {
                modes.iter().map(|mode| mode.gain[color]).max().unwrap_or(0)
            })
        })
        .collect();
    let mut search = Search {
        groups,
        capacities,
        fixed_with_reserve,
        generic,
        failed: HashSet::new(),
        visits: 0,
    };
    let mut steps = Vec::new();
    let remaining = ((1u128 << groups.len()) - 1) & !excluded;
    let result = search.visit(remaining, initial, &mut steps)?;
    Some((result.is_some(), steps, result.unwrap_or(initial)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn first_legal_order_pays_each_price_before_its_output() {
        let colorless = [0, 0, 0, 0, 0, 1];
        let blue = [0, 1, 0, 0, 0, 0];
        let green = [0, 0, 0, 0, 2, 0];
        let groups = [
            vec![FundingMode {
                gain: green,
                price: Some((blue, 0)),
            }],
            vec![FundingMode {
                gain: blue,
                price: Some((colorless, 0)),
            }],
        ];
        assert_eq!(
            ordered_unrestricted(&groups, colorless, green, 0, [0; 6]),
            Some((true, vec![(1, 0, colorless), (0, 0, blue)], green))
        );
        assert_eq!(
            ordered_unrestricted(&groups, [0; 6], green, 0, [0; 6]),
            Some((false, Vec::new(), [0; 6]))
        );
    }
}
