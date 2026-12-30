//! Typed bodies of source-independent abilities on the ordinary stack.

use crate::game::state::SeatId;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum IntrinsicRule {
    MonarchDraw,
    AcquireMonarch { player: SeatId },
}

impl IntrinsicRule {
    pub fn label(self) -> &'static str {
        match self {
            Self::MonarchDraw => "Monarch draw",
            Self::AcquireMonarch { .. } => "Monarch transfer",
        }
    }
}
