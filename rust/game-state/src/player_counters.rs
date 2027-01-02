//! Ordered and atomic resource mutations for public player counters.

use np_game_types::identity::SeatId;

pub use np_game_types::counter::PlayerCounterName;

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PlayerCounterTransition {
    pub seat: SeatId,
    pub counter: PlayerCounterName,
    pub before: u32,
    pub after: u32,
}
