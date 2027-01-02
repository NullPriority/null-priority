//! Elapsed upkeep boundaries in the same object-control clock domain.

use serde::{Deserialize, Serialize};

use crate::core::StateError;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepStamp {
    pub turn_sequence: u64,
    pub step_occurrence: u64,
    pub control_clock: u64,
}

impl UpkeepStamp {
    pub const fn is_ordered_before(self, later: Self) -> bool {
        self.turn_sequence > 0
            && self.turn_sequence <= later.turn_sequence
            && self.step_occurrence < later.step_occurrence
            && self.control_clock <= later.control_clock
    }

    pub fn validate(self) -> Result<(), StateError> {
        if self.turn_sequence == 0 {
            return Err(StateError::InvalidSnapshot(
                "upkeep stamp requires a positive turn sequence",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct UpkeepBoundary {
    pub current: UpkeepStamp,
    pub previous: Option<UpkeepStamp>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub imported_previous_control_clock: Option<u64>,
}

impl UpkeepBoundary {
    pub fn new(
        current: UpkeepStamp,
        previous: Option<UpkeepStamp>,
        imported_previous_control_clock: Option<u64>,
    ) -> Result<Self, StateError> {
        let boundary = Self {
            current,
            previous,
            imported_previous_control_clock,
        };
        boundary.validate()?;
        Ok(boundary)
    }

    pub fn previous_control_clock(self) -> Option<u64> {
        self.previous
            .map(|stamp| stamp.control_clock)
            .or(self.imported_previous_control_clock)
    }

    pub fn validate(self) -> Result<(), StateError> {
        self.current.validate()?;
        if let Some(previous) = self.previous {
            previous.validate()?;
            if self.imported_previous_control_clock.is_some()
                || !previous.is_ordered_before(self.current)
            {
                return Err(StateError::InvalidSnapshot(
                    "upkeep boundary has stale, future or unordered clocks",
                ));
            }
        } else if self
            .imported_previous_control_clock
            .is_some_and(|clock| clock > self.current.control_clock)
        {
            return Err(StateError::InvalidSnapshot(
                "upkeep boundary has stale, future or unordered clocks",
            ));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn upkeep_boundary_validates_ordering_and_imported_clock() {
        let first = UpkeepStamp {
            turn_sequence: 1,
            step_occurrence: 2,
            control_clock: 10,
        };
        let second = UpkeepStamp {
            turn_sequence: 2,
            step_occurrence: 5,
            control_clock: 12,
        };
        let boundary = UpkeepBoundary::new(second, Some(first), None).expect("valid");
        assert_eq!(boundary.previous_control_clock(), Some(10));
        assert!(UpkeepBoundary::new(first, Some(second), None).is_err());
        assert!(UpkeepBoundary::new(second, Some(first), Some(10)).is_err());
        assert!(UpkeepBoundary::new(first, None, Some(11)).is_err());
        assert_eq!(
            UpkeepBoundary::new(first, None, Some(9))
                .expect("valid imported")
                .previous_control_clock(),
            Some(9)
        );
    }
}
