//! Closed private selections used by authored native effect instructions.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibrarySelection {
    /// Preserve an exact looked-at prefix in the chosen top-to-bottom order.
    OrderTop {
        count: u16,
    },
    /// Choose one of the current top two into hand, then put the rest on bottom.
    TopToHand {
        look: u16,
    },
    SearchLand {
        search: LandSearch,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LandSearch {
    pub selector: LandSelector,
    pub placement: LandPlacement,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandSelector {
    Basic,
    Forest,
    Plains,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandPlacement {
    Battlefield,
    BattlefieldTapped,
    /// The ordered first result enters tapped, the second goes to hand.
    /// Both chosen results are revealed. Either count may fail to find.
    FirstTappedSecondToHand,
}

impl LandSearch {
    pub(crate) fn is_closed(self) -> bool {
        matches!(
            (self.selector, self.placement),
            (
                LandSelector::Basic,
                LandPlacement::BattlefieldTapped | LandPlacement::FirstTappedSecondToHand
            ) | (
                LandSelector::Forest | LandSelector::Plains,
                LandPlacement::Battlefield
            )
        )
    }

    pub(crate) fn maximum(self) -> usize {
        if self.placement == LandPlacement::FirstTappedSecondToHand {
            2
        } else {
            1
        }
    }
}

impl LibrarySelection {
    pub(crate) fn is_closed(self) -> bool {
        match self {
            // Counts are the exact initial source cohort. A short library
            // reduces the domain, never the authored operand.
            Self::OrderTop { count } => count == 3,
            Self::TopToHand { look } => matches!(look, 2 | 3),
            Self::SearchLand { search } => search.is_closed(),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandSelection {
    Discard { count: u16 },
    PutLand,
    PutLandTapped,
}

impl HandSelection {
    pub(crate) fn is_closed(self) -> bool {
        match self {
            Self::Discard { count } => matches!(count, 1 | 2),
            Self::PutLand | Self::PutLandTapped => true,
        }
    }
}
