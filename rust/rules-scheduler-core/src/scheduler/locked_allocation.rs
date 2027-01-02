//! Arithmetic and ordered identity checks over an already issued distinct
//! target domain. The rules owner sets the quantities from the authored
//! announcement and retains the result on the exact resolving stack item.

use super::replies::ReplyCompleteness;
use crate::game::wire::{Error, ErrorCode, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AllocatedTarget {
    pub target: Target,
    pub amount: u32,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum QuantityRule {
    Divide { total: u32 },
    PerTarget { amount: u32 },
}

pub struct IssuedAllocation<'a> {
    pub targets: &'a [Target],
    pub minimum: usize,
    pub maximum: usize,
    pub quantity: QuantityRule,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AllocationProgress {
    pub remaining_amount: Option<u32>,
    pub remaining_required_targets: usize,
    pub can_finish: bool,
}

pub fn validate_locked_allocation(
    issued: IssuedAllocation<'_>,
    selected: &[AllocatedTarget],
    completeness: ReplyCompleteness,
) -> Result<AllocationProgress, Error> {
    let legal: BTreeSet<_> = issued.targets.iter().collect();
    if legal.len() != issued.targets.len()
        || issued.minimum > issued.maximum
        || issued.minimum > legal.len()
    {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Issued allocation domain is inconsistent",
        ));
    }
    if selected.len() > issued.maximum {
        return Err(invalid("Too many allocated targets"));
    }
    let mut seen = BTreeSet::new();
    let mut remaining_amount = match issued.quantity {
        QuantityRule::Divide { total } => Some(total),
        QuantityRule::PerTarget { .. } => None,
    };
    for AllocatedTarget { target, amount } in selected {
        if !legal.contains(target) || !seen.insert(target) {
            return Err(invalid("Allocated target was duplicated or not offered"));
        }
        match issued.quantity {
            QuantityRule::Divide { .. } if *amount > 0 => {
                remaining_amount = Some(
                    remaining_amount
                        .and_then(|rest| rest.checked_sub(*amount))
                        .ok_or_else(|| invalid("Division exceeded its locked quantity"))?,
                );
            }
            QuantityRule::PerTarget { amount: locked } if *amount == locked => {}
            _ => {
                return Err(invalid(
                    "Target allocation differs from its locked quantity",
                ));
            }
        }
    }

    let remaining_required_targets = issued.minimum.saturating_sub(selected.len());
    let remaining_offers = legal
        .len()
        .min(issued.maximum)
        .saturating_sub(selected.len());
    if let Some(rest) = remaining_amount
        && (u64::from(rest) < remaining_required_targets as u64
            || rest > 0 && remaining_offers == 0)
    {
        return Err(invalid(
            "Remaining division cannot reach a legal complete selection",
        ));
    }
    let can_finish =
        remaining_required_targets == 0 && remaining_amount.is_none_or(|rest| rest == 0);
    if completeness == ReplyCompleteness::Complete && !can_finish {
        return Err(invalid("Expected the complete locked allocation"));
    }
    Ok(AllocationProgress {
        remaining_amount,
        remaining_required_targets,
        can_finish,
    })
}

fn invalid(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::SeatId;

    fn player(seat: u16) -> Target {
        Target::Player { seat: SeatId(seat) }
    }

    fn allocate(seat: u16, amount: u32) -> AllocatedTarget {
        AllocatedTarget {
            target: player(seat),
            amount,
        }
    }

    #[test]
    fn a_division_keeps_positive_individual_allocations_and_exact_total() {
        let targets = [player(1), player(2), player(3)];
        let offer = || IssuedAllocation {
            targets: &targets,
            minimum: 2,
            maximum: 3,
            quantity: QuantityRule::Divide { total: 4 },
        };
        assert_eq!(
            AllocationProgress {
                remaining_amount: Some(2),
                remaining_required_targets: 1,
                can_finish: false
            },
            validate_locked_allocation(offer(), &[allocate(2, 2)], ReplyCompleteness::Prefix)
                .unwrap()
        );
        assert!(
            validate_locked_allocation(
                offer(),
                &[allocate(2, 2), allocate(1, 2)],
                ReplyCompleteness::Complete
            )
            .unwrap()
            .can_finish
        );
        assert!(
            validate_locked_allocation(offer(), &[allocate(2, 4)], ReplyCompleteness::Prefix)
                .is_err()
        );
        assert!(
            validate_locked_allocation(
                offer(),
                &[allocate(2, 2), allocate(2, 2)],
                ReplyCompleteness::Complete
            )
            .is_err()
        );
        assert!(
            validate_locked_allocation(
                offer(),
                &[allocate(2, 0), allocate(1, 4)],
                ReplyCompleteness::Complete
            )
            .is_err()
        );
    }

    #[test]
    fn multikicker_distinct_targets_keep_equal_announced_x_even_when_zero() {
        let targets = [player(1), player(2), player(3)];
        // Caller derives two targets from the actual 1 + one kicker payment.
        let offer = || IssuedAllocation {
            targets: &targets,
            minimum: 2,
            maximum: 2,
            quantity: QuantityRule::PerTarget { amount: 0 },
        };
        assert!(
            validate_locked_allocation(
                offer(),
                &[allocate(3, 0), allocate(1, 0)],
                ReplyCompleteness::Complete
            )
            .unwrap()
            .can_finish
        );
        assert!(
            validate_locked_allocation(
                offer(),
                &[allocate(3, 0), allocate(1, 1)],
                ReplyCompleteness::Complete
            )
            .is_err()
        );
        assert!(
            validate_locked_allocation(
                offer(),
                &[allocate(3, 0), allocate(4, 0)],
                ReplyCompleteness::Complete
            )
            .is_err()
        );
    }
}
