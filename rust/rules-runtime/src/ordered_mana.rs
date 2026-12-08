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

pub(crate) struct LifeBudget<'a> {
    pub initial: i64,
    pub debits: &'a [Vec<i64>],
}

struct Search<'a> {
    groups: &'a [Vec<FundingMode>],
    life_debits: Option<&'a [Vec<i64>]>,
    capacities: Vec<Pool>,
    fixed_with_reserve: Pool,
    generic: i64,
    failed: HashSet<(u128, Pool, Option<i64>)>,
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
        life: Option<i64>,
        steps: &mut Vec<OrderedStep>,
    ) -> Option<Option<Pool>> {
        self.visits += 1;
        if self.visits > VISIT_LIMIT {
            return None;
        }
        if self.payable(pool) {
            return Some(Some(pool));
        }
        let key = (remaining, pool, life);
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
                    let next_life = match (life, self.life_debits) {
                        (Some(available), Some(debits)) => {
                            let debit = debits[index][mode_index];
                            if debit > available {
                                continue;
                            }
                            Some(available - debit)
                        }
                        _ => None,
                    };
                    let (fixed_price, generic_price) = mode.price.unwrap_or(([0; 6], 0));
                    for payment in ManaPaymentBundles::new(pool, fixed_price, generic_price) {
                        let mut next = pool;
                        for color in 0..6 {
                            next[color] =
                                (pool[color] - payment[color]).checked_add(mode.gain[color])?;
                        }
                        steps.push((index, mode_index, payment));
                        if let Some(final_pool) =
                            self.visit(remaining ^ bit, next, next_life, steps)?
                        {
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
    ordered_unrestricted_excluding(groups, initial, fixed, generic, reserve, 0, None)
}

pub(crate) fn ordered_unrestricted_excluding(
    groups: &[Vec<FundingMode>],
    initial: Pool,
    fixed: Pool,
    generic: i64,
    reserve: Pool,
    excluded: u128,
    life_budget: Option<LifeBudget<'_>>,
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
    if let Some(budget) = &life_budget {
        if budget.initial < 0
            || budget.debits.len() != groups.len()
            || budget.debits.iter().zip(groups).any(|(debits, modes)| {
                debits.len() != modes.len() || debits.iter().any(|&debit| debit < 0)
            })
        {
            return None;
        }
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
        life_debits: life_budget.as_ref().map(|budget| budget.debits),
        capacities,
        fixed_with_reserve,
        generic,
        failed: HashSet::new(),
        visits: 0,
    };
    let mut steps = Vec::new();
    let remaining = ((1u128 << groups.len()) - 1) & !excluded;
    let result = search.visit(
        remaining,
        initial,
        life_budget.map(|budget| budget.initial),
        &mut steps,
    )?;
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

    #[test]
    fn matching_pool_and_sources_do_not_merge_paths_with_different_life() {
        let white = [1, 0, 0, 0, 0, 0];
        let green = [0, 0, 0, 0, 1, 0];
        let free_mana = || FundingMode {
            gain: white,
            price: None,
        };
        let groups = [
            vec![free_mana(), free_mana()],
            vec![FundingMode {
                gain: green,
                price: Some((white, 0)),
            }],
        ];
        let debits = [vec![2, 0], vec![2]];
        assert_eq!(
            ordered_unrestricted_excluding(
                &groups,
                [0; 6],
                green,
                0,
                [0; 6],
                0,
                Some(LifeBudget {
                    initial: 2,
                    debits: &debits
                }),
            ),
            Some((true, vec![(0, 1, [0; 6]), (1, 0, white)], green))
        );
    }
}
