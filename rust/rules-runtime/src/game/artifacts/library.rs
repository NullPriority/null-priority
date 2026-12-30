//! Closed ordinary library instructions. A catalog contains no inspected cards.

use super::action_targets::{is_false, validate_positive_u16};
use super::instruction::invalid_artifact;
use super::private_selection::{LandPlacement, LandSearch, LandSelector, LibrarySelection};
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ImpulseDuration {
    #[default]
    UntilEndOfNextTurn,
    ThisTurn,
}

impl ImpulseDuration {
    pub(super) fn is_default(&self) -> bool {
        matches!(self, Self::UntilEndOfNextTurn)
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MillPlayer {
    #[default]
    Controller,
    Target {
        slot: u8,
    },
    AllActive,
    Opponents,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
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
        #[serde(default, skip_serializing_if = "ImpulseDuration::is_default")]
        duration: ImpulseDuration,
    },
    /// Look at the top `count` cards of your library, put any number into your
    /// graveyard, and put the rest back on top in any order (CR 701.42).
    Surveil {
        count: u16,
    },
    /// Put the top `count` cards of the selected player's library into their graveyard (CR 701.13).
    Mill {
        count: u16,
        #[serde(default)]
        player: MillPlayer,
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

impl BasicLandDestination {
    pub(crate) const fn to_land_placement(self) -> LandPlacement {
        match self {
            Self::BattlefieldTapped => LandPlacement::BattlefieldTapped,
            Self::HandRevealed => LandPlacement::HandRevealed,
        }
    }

    pub(crate) const fn reveals_selection(self) -> bool {
        matches!(self, Self::HandRevealed)
    }
}

impl LibraryInstruction {
    pub fn is_closed(self) -> bool {
        match self {
            Self::Scry { count } | Self::Surveil { count } | Self::Mill { count, .. } => count != 0,
            Self::SearchBasicLand { .. }
            | Self::Shuffle
            | Self::RevealLandOrHand
            | Self::Explore { .. } => true,
            Self::SearchTargetControllerBasic { slot } => slot == 0,
            Self::Selection { selection } => selection.is_closed(),
            Self::ExileTopAndPermit {
                count,
                graveyard_free,
                duration,
            } => matches!(
                (count, graveyard_free, duration),
                (2, false, ImpulseDuration::UntilEndOfNextTurn)
                    | (3, true, ImpulseDuration::UntilEndOfNextTurn)
            ),
        }
    }

    pub(crate) fn requires_v6(self) -> bool {
        match self {
            Self::SearchTargetControllerBasic { .. } | Self::RevealLandOrHand => true,
            Self::Selection { selection } => {
                matches!(selection, LibrarySelection::TopToHand { look: 3 })
                    || selection.requires_v6()
            }
            Self::ExileTopAndPermit { .. } => !self.is_closed(),
            _ => false,
        }
    }

    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::Scry { count } => validate_positive_u16(count, "scry count must be positive")
                .map_err(invalid_artifact),
            Self::Surveil { count } => {
                validate_positive_u16(count, "surveil count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::Mill { count, .. } => validate_positive_u16(count, "mill count must be positive")
                .map_err(invalid_artifact),
            Self::ExileTopAndPermit { count, .. } => {
                validate_positive_u16(count, "impulse exile count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::Selection { selection } => selection.validate(),
            Self::SearchBasicLand { .. }
            | Self::Shuffle
            | Self::SearchTargetControllerBasic { .. }
            | Self::RevealLandOrHand
            | Self::Explore { .. } => Ok(()),
        }
    }

    /// Map any land-search instruction (including `HandRevealed`) to its `LandSearch` spec.
    pub(crate) fn land_search(self) -> Option<LandSearch> {
        match self {
            Self::Selection {
                selection: LibrarySelection::SearchLand { search },
            } => Some(search),
            Self::SearchBasicLand { destination } => Some(LandSearch {
                selector: LandSelector::Basic,
                placement: destination.to_land_placement(),
            }),
            Self::SearchTargetControllerBasic { .. } => Some(LandSearch {
                selector: LandSelector::Basic,
                placement: LandPlacement::BattlefieldTapped,
            }),
            _ => None,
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exile_top_and_permit_defaults_and_this_turn_v6_gating() {
        let legacy: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "exile_top_and_permit",
            "count": 2
        }))
        .unwrap();
        assert_eq!(
            legacy,
            LibraryInstruction::ExileTopAndPermit {
                count: 2,
                graveyard_free: false,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            }
        );
        assert!(legacy.clone().is_closed());
        assert!(!legacy.clone().requires_v6());
        assert!(legacy.validate().is_ok());

        let junk = LibraryInstruction::ExileTopAndPermit {
            count: 1,
            graveyard_free: false,
            duration: ImpulseDuration::ThisTurn,
        };
        assert!(!junk.clone().is_closed());
        assert!(junk.clone().requires_v6());
        assert!(junk.clone().validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(serde_json::to_value(&junk).unwrap())
                .unwrap(),
            junk
        );

        assert!(LibraryInstruction::ExileTopAndPermit {
            count: 0,
            graveyard_free: false,
            duration: ImpulseDuration::ThisTurn,
        }
        .validate()
        .is_err());
        assert!(LibraryInstruction::Scry { count: 0 }.validate().is_err());
        assert!(LibraryInstruction::Surveil { count: 0 }.validate().is_err());
        assert!(LibraryInstruction::Mill {
            count: 0,
            player: MillPlayer::Controller,
        }
        .validate()
        .is_err());

        // Non-closed ExileTopAndPermit counts also require schema-v6.
        let wide_impulse = LibraryInstruction::ExileTopAndPermit {
            count: 4,
            graveyard_free: false,
            duration: ImpulseDuration::UntilEndOfNextTurn,
        };
        assert!(!wide_impulse.clone().is_closed());
        assert!(wide_impulse.clone().requires_v6());
        assert!(wide_impulse.validate().is_ok());

        // HandRevealed mapping helpers.
        assert_eq!(
            BasicLandDestination::HandRevealed.to_land_placement(),
            LandPlacement::HandRevealed
        );
        assert!(BasicLandDestination::HandRevealed.reveals_selection());
        assert!(!BasicLandDestination::BattlefieldTapped.reveals_selection());
        assert_eq!(
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            }
            .land_search(),
            Some(LandSearch {
                selector: LandSelector::Basic,
                placement: LandPlacement::HandRevealed,
            })
        );
        assert_eq!(
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            }
            .selection(),
            None
        );

        // deny_unknown_fields on LibraryInstruction.
        assert!(serde_json::from_value::<LibraryInstruction>(serde_json::json!({
            "kind": "scry",
            "count": 1,
            "extra": true
        }))
        .is_err());
    }

    #[test]
    fn mill_player_serde_default_and_roundtrip() {
        let legacy: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "mill",
            "count": 2
        }))
        .unwrap();
        assert_eq!(
            legacy,
            LibraryInstruction::Mill {
                count: 2,
                player: MillPlayer::Controller,
            }
        );

        for player in [
            MillPlayer::Controller,
            MillPlayer::Target { slot: 0 },
            MillPlayer::AllActive,
            MillPlayer::Opponents,
        ] {
            let instr = LibraryInstruction::Mill { count: 3, player };
            let encoded = serde_json::to_value(&instr).unwrap();
            assert_eq!(
                serde_json::from_value::<LibraryInstruction>(encoded).unwrap(),
                instr
            );
        }
    }
}
