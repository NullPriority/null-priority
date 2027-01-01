//! Viewer and target addresses; these values do not authorize a game action.

use serde::{Deserialize, Serialize};

use crate::identity::{ObjectRef, SeatId, StackId};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "seat")]
pub enum Viewer {
    Seat(SeatId),
    Spectator,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum Target {
    Player { seat: SeatId },
    Object { object: ObjectRef },
    Stack { stack: StackId },
}
