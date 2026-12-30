//! Closed ordinary library instructions. A catalog contains no inspected cards.

use super::private_selection::{LandPlacement, LandSearch, LandSelector, LibrarySelection};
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
    Selection {
        selection: LibrarySelection,
    },
    Shuffle,
    SearchTargetControllerBasic { slot: u8 },
    RevealLandOrHand,
    ExileTopAndPermit {
        count: u16,
        #[serde(default, skip_serializing_if = "is_false")]
        graveyard_free: bool,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandDestination {
    BattlefieldTapped,
}

impl LibraryInstruction {
    pub fn is_closed(self) -> bool {
        match self {
            Self::Scry { count } => count != 0,
            Self::SearchBasicLand { .. } | Self::Shuffle | Self::RevealLandOrHand => true,
            Self::SearchTargetControllerBasic { slot } => slot == 0,
            Self::Selection { selection } => selection.is_closed(),
            Self::ExileTopAndPermit {
                count,
                graveyard_free,
            } => matches!((count, graveyard_free), (2, false) | (3, true)),
        }
    }

    /// Old basic search wire and wider authored search use the same selector.
    pub(crate) fn selection(self) -> Option<LibrarySelection> {
        match self {
            Self::Selection { selection } => Some(selection),
            Self::SearchBasicLand { .. } | Self::SearchTargetControllerBasic { .. } => Some(LibrarySelection::SearchLand {
                search: LandSearch {
                    selector: LandSelector::Basic,
                    placement: LandPlacement::BattlefieldTapped,
                },
            }),
            _ => None,
        }
    }
}

fn is_false(value: &bool) -> bool {
    !*value
}
