//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::locked_allocation`.

pub use np_rules_scheduler_core::scheduler::locked_allocation::*;

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::replies::ReplyCompleteness;
    use crate::game::state::SeatId;
    use crate::game::wire::Target;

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
