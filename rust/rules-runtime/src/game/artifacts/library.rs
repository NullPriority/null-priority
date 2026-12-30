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
    /// Look at the top `count` cards of your library, put any number into your
    /// graveyard, and put the rest back on top in any order (CR 701.42).
    Surveil {
        count: u16,
    },
    /// Put the top `count` cards of your library into your graveyard (CR 701.13).
    Mill {
        count: u16,
    },
    /// Reveal the top card of the exploring permanent's controller's library.
    /// Lands go to hand; otherwise put a +1/+1 counter on the permanent and
    /// optionally put the card into the graveyard (CR 701.44).
    /// `target: None` explores the source permanent; `Some(slot)` explores that target.
    Explore {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target: Option<u8>,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandDestination {
    BattlefieldTapped,
    HandRevealed,
}

impl LibraryInstruction {
    pub fn is_closed(self) -> bool {
        match self {
            Self::Scry { count } | Self::Surveil { count } | Self::Mill { count } => count != 0,
            Self::SearchBasicLand { .. }
            | Self::Shuffle
            | Self::RevealLandOrHand
            | Self::Explore { .. } => true,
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
            Self::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            }
            | Self::SearchTargetControllerBasic { .. } => Some(LibrarySelection::SearchLand {
                search: LandSearch {
                    selector: LandSelector::Basic,
                    placement: LandPlacement::BattlefieldTapped,
                },
            }),
            // HandRevealed uses its dedicated reveal-to-hand resume path.
            _ => None,
        }
    }
}

fn is_false(value: &bool) -> bool {
    !*value
}
