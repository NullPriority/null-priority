//! Thin forwarding shim over `np_rules_scheduler_flows::runestone`.

pub use np_rules_scheduler_flows::runestone::*;

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::SeatId;
    use np_rules_scheduler_flows::runestone::{has_distinct_domain, land_window_open};
    #[test]
    fn runestone_land_play_needs_its_own_turn_and_unspent_quota() {
        assert!(land_window_open(SeatId(1), SeatId(1), 1));
        assert!(land_window_open(SeatId(1), SeatId(1), 2));
        assert!(!land_window_open(SeatId(0), SeatId(1), 2));
        assert!(!land_window_open(SeatId(1), SeatId(1), 0));
    }

    #[test]
    fn runestone_cohort_is_at_most_two_distinct_incarnations() {
        assert!(has_distinct_domain::<u32>(&[]));
        assert!(has_distinct_domain(&[1, 2]));
        assert!(!has_distinct_domain(&[1, 1]));
        assert!(!has_distinct_domain(&[1, 2, 3]));
    }
}
