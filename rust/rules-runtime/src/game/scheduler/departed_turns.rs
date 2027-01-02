//! Thin forwarding shim over `np_rules_scheduler_flows::departed_turns`.

pub use np_rules_scheduler_flows::departed_turns::{
    DepartedTurnBoundary, TurnDeparture, has_departed_turn_visit_after,
};
use np_rules_scheduler_flows::departed_turns as fl;
use super::FLOWS;
use crate::game::events::EventId;
use crate::game::scheduler::TurnEntryId;
use crate::game::state::{SeatId, State};
use crate::game::wire::Error;

pub(super) fn retire_on_elimination(state: &mut State, owner: SeatId, elimination: EventId) -> Result<(), Error> {
    fl::retire_on_elimination(&FLOWS, state, owner, elimination)
}
pub(super) fn visit(state: &mut State, owner: SeatId, extra: Option<(TurnEntryId, EventId)>, next_normal: Option<SeatId>) -> Result<(), Error> {
    fl::visit(&FLOWS, state, owner, extra, next_normal)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use np_rules_scheduler_flows::departed_turns::missing_before_normal;

    #[test]
    fn missing_boundaries_follow_direction_and_stop_at_the_next_live_seat() {
        let [a, b, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
        let active = |seat| seat != b;
        assert_eq!(
            [b],
            missing_before_normal([b, c, d, a], c, active)
                .unwrap()
                .as_slice()
        );
        assert!(
            missing_before_normal([d, c, b, a], d, active)
                .unwrap()
                .is_empty()
        );
        assert!(missing_before_normal([d, c, b, a], c, active).is_err());
        assert_eq!(
            [b],
            missing_before_normal([b, a, d, c], a, active)
                .unwrap()
                .as_slice()
        );
    }
}
