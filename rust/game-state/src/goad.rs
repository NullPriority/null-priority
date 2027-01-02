//! Committed Goad designations on the current permanent incarnation.

use np_game_types::identity::{EventId, SeatId};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum GoadExpiry {
    NextTurn { turns_begun: u64 },
    RestOfGame,
}

impl GoadExpiry {
    pub fn expired_at(self, turn: u64) -> bool {
        matches!(self, Self::NextTurn { turns_begun } if turns_begun <= turn)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GoadDesignation {
    pub goader: SeatId,
    pub expiry: GoadExpiry,
    pub created: EventId,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn goad_expiry_and_serde_roundtrip() {
        let next_turn = GoadExpiry::NextTurn { turns_begun: 3 };
        assert!(!next_turn.expired_at(2));
        assert!(next_turn.expired_at(3));
        assert!(!GoadExpiry::RestOfGame.expired_at(999));

        let designation = GoadDesignation {
            goader: SeatId(1),
            expiry: next_turn,
            created: EventId(7),
        };
        let encoded = serde_json::to_string(&designation).unwrap();
        assert_eq!(
            serde_json::from_str::<GoadDesignation>(&encoded).unwrap(),
            designation
        );
    }
}
