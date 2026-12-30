//! Closed ordinary library instructions. A catalog contains no inspected cards.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibraryInstruction {
    Scry {
        count: u16,
    },
    /// Search the resolving controller's own hidden library for up to one
    /// basic land, put the chosen card onto the battlefield tapped, then shuffle.
    SearchBasicLand {
        destination: BasicLandDestination,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandDestination {
    BattlefieldTapped,
}

impl LibraryInstruction {
    pub fn is_closed(self) -> bool {
        !matches!(self, Self::Scry { count: 0 })
    }
}
