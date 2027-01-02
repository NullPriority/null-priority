//! The fixed seat ring used until the next committed turn boundary.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use np_rules_state_data::state::SeatId;
use np_rules_state_data::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InfluenceOrigin {
    Ordinary,
    Restart,
    Planar,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InfluenceTurn {
    pub sequence: u64,
    pub active: SeatId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InfluenceSnapshot {
    pub turn: InfluenceTurn,
    seats: Vec<SeatId>,
    radii: Vec<u32>,
    planechase: bool,
    grand_melee: bool,
}

impl InfluenceSnapshot {
    pub fn freeze(
        turn: InfluenceTurn,
        seats: Vec<SeatId>,
        radii: Vec<u32>,
        planechase: bool,
        grand_melee: bool,
    ) -> Result<Self, Error> {
        let snapshot = Self { turn, seats, radii, planechase, grand_melee };
        snapshot.validate_for(turn)?;
        Ok(snapshot)
    }

    pub fn validate_for(&self, current: InfluenceTurn) -> Result<(), Error> {
        if self.turn != current {
            return Err(invalid("invalid or stale turn-start influence snapshot"));
        }
        self.validate_ring()
    }

    pub fn seats(&self) -> &[SeatId] {
        &self.seats
    }

    pub fn reaches(&self, controller: SeatId, subject: SeatId, origin: InfluenceOrigin) -> Result<bool, Error> {
        self.validate_ring()?;
        let start = self.position(controller)?;
        let end = self.position(subject)?;
        if origin == InfluenceOrigin::Restart
            || (origin == InfluenceOrigin::Planar && self.planechase && !self.grand_melee)
        {
            return Ok(true);
        }
        let distance = start.abs_diff(end);
        let distance = distance.min(self.seats.len() - distance);
        Ok(distance <= self.radii[start] as usize)
    }

    fn validate_ring(&self) -> Result<(), Error> {
        if self.turn.sequence == 0
            || self.seats.len() != self.radii.len()
            || !self.seats.contains(&self.turn.active)
            || self.seats.iter().collect::<BTreeSet<_>>().len() != self.seats.len()
        {
            return Err(invalid("invalid or stale turn-start influence snapshot"));
        }
        Ok(())
    }

    fn position(&self, seat: SeatId) -> Result<usize, Error> {
        self.seats.iter().position(|&entry| entry == seat)
            .ok_or_else(|| invalid("seat is absent from the frozen influence ring"))
    }
}

fn invalid(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, detail)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_later_departure_does_not_shorten_the_frozen_ring() {
        let [a, departed, c, d] = [SeatId(0), SeatId(1), SeatId(2), SeatId(3)];
        let turn = InfluenceTurn { sequence: 7, active: a };
        let ring = InfluenceSnapshot::freeze(turn, vec![a, departed, c, d], vec![1; 4], true, false).unwrap();
        assert!(!ring.reaches(a, c, InfluenceOrigin::Ordinary).unwrap());
        assert!(ring.reaches(a, c, InfluenceOrigin::Planar).unwrap());
        assert!(ring.validate_for(InfluenceTurn { sequence: 8, active: c }).is_err());
        let subsequent = InfluenceSnapshot::freeze(
            InfluenceTurn { sequence: 8, active: c }, vec![a, c, d], vec![1; 3], true, false,
        ).unwrap();
        assert!(subsequent.reaches(a, c, InfluenceOrigin::Ordinary).unwrap());
    }
}
