//! Static action-permission descriptors and structural validation.

use serde::{Deserialize, Serialize};
use np_game_types::error::{Error, ErrorCode};

pub const HANDLER_LIBRARY_TOP_VISIBILITY: &str = "permission.action.library-top-visibility.v1";
pub const HANDLER_ADDITIONAL_LAND_PLAY: &str = "permission.action.additional-land-play.v1";
pub const HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS: &str =
    "permission.action.additional-land-play.all-players.v1";
pub const HANDLER_OPENING_HAND_BATTLEFIELD: &str = "permission.action.opening-hand-battlefield.v1";
pub const HANDLER_LAND_PLAY_OWN_GRAVEYARD: &str = "permission.action.land-play-own-graveyard.v1";
pub const HANDLER_HAND_VISIBILITY_V1: &str = "permission.action.hand-visibility.v1";
pub const HANDLER_LIBRARY_SEARCH_RULE_V1: &str = "permission.action.library-search-rule.v1";
pub const HANDLER_EQUIP_INSTANT_V1: &str = "permission.action.equip-instant.v1";
pub const HANDLER_DOUBLE_TAP_MANA_V1: &str = "permission.action.double-tap-mana.v1";
pub const HANDLER_TRIPLE_TAP_MANA_V1: &str = "permission.action.triple-tap-mana.v1";
pub const HANDLER_TRIPLE_BASIC_LAND_TAP_MANA_V1: &str =
    "permission.action.triple-basic-land-tap-mana.v1";
pub const HANDLER_MANA_ANY_COLOR_V1: &str = "permission.action.mana-any-color.v1";
pub const HANDLER_MANA_ANY_TYPE_CREATURE_V1: &str = "permission.action.mana-any-type-creature.v1";
pub const HANDLER_MANA_WHITE_AS_RED_V1: &str = "permission.action.mana-white-as-red.v1";

/// Which players' libraries are affected by a static `library-top-visibility` rule.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryTopScope {
    Controller,
    AllPlayers,
}

/// Who may see the top card of an affected library.
///
/// `Controller` is strictly private (look-at-top): opponents and spectators must
/// never observe the top card occurrence through this permission.
/// `Public` reveals the top card to every viewer (seats and spectators).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryTopVisibility {
    Controller,
    Public,
}

/// Which players receive additional land plays from a static land-play permission.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandPlayScope {
    Controller,
    AllPlayers,
}

/// Which players' hands are revealed by `permission.action.hand-visibility.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandVisibilityScope {
    AllPlayers,
    SourceOpponents,
}

/// Restriction mode for `permission.action.library-search-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibrarySearchRuleMode {
    Prohibit,
    ProhibitControllerEffect,
    Top,
}

/// Player scope for `permission.action.library-search-rule.v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibrarySearchPlayerScope {
    All,
    Opponents,
}

/// Mana spending equivalence granted by `static-mana-spending-v1`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticManaSpendingMode {
    AnyColor,
    AnyTypeCreature,
    WhiteAsRed,
}

/// Struct wrapper for `StaticActionPermission::StaticManaSpending` so internal
/// serde tagging (`#[serde(tag = "kind")]`) stays flat and valid JSON.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticManaSpendingSpec {
    pub mode: StaticManaSpendingMode,
}

impl StaticManaSpendingSpec {
    pub const fn requires_v6(self) -> bool {
        true
    }
}

/// Closed typed representation of the static `action.permission` families.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum StaticActionPermission {
    /// `permission.action.library-top-visibility.v1`
    LibraryTopVisibility {
        scope: LibraryTopScope,
        visibility: LibraryTopVisibility,
    },
    /// Private look at the controller's top card and ordinary play of their top land.
    LookAndPlayOwnLibraryTopLands,
    /// The printed land may be played after its authenticated discard this turn.
    MayhemOwnLand,
    /// `permission.action.additional-land-play.v1` and `.all-players.v1`
    AdditionalLandPlay {
        scope: LandPlayScope,
        amount: u32,
    },
    /// `permission.action.opening-hand-battlefield.v1` (CR 103.6 Leylines)
    OpeningHandBattlefield {
        requires_complete_card_program: bool,
    },
    /// `permission.action.land-play-own-graveyard.v1` (Crucible of Worlds, etc.)
    LandPlayOwnGraveyard,
    /// `permission.action.hand-visibility.v1` (*Revelation*, *Wandering Eye*, etc.; 4 cards)
    PublicHandVisibility {
        scope: HandVisibilityScope,
    },
    /// `permission.action.library-search-rule.v1` (*Mindlock Orb*, *Aven Mindcensor*, etc.; 3 cards)
    FixedLibrarySearchRule {
        requires_complete_card_program: bool,
        mode: LibrarySearchRuleMode,
        player_scope: LibrarySearchPlayerScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        top_count: Option<u32>,
    },
    /// `permission.action.equip-instant.v1` (*Leonin Shikari*; 1 card)
    ActivateEquipAtInstant,
    /// `tap-for-mana-production-multiplier-v1` (*Mana Reflection*, *Nyxbloom Ancient*, *Virtue of Strength*; 3 cards)
    TapManaMultiplier {
        multiplier: u32,
        basic_lands_only: bool,
    },
    /// `static-mana-spending-v1` (*Chromatic Orrery*, *Vizier of the Menagerie*, *Sunglasses of Urza*; 3 cards)
    StaticManaSpending(StaticManaSpendingSpec),
}

impl StaticActionPermission {
    pub const fn requires_v6(self) -> bool {
        true
    }
}

/// Validate that a [`StaticActionPermission`] matches the closed wave5 corpus shapes.
pub fn validate_static_permission(permission: StaticActionPermission) -> Result<(), Error> {
    match permission {
        StaticActionPermission::LibraryTopVisibility {
            scope: LibraryTopScope::AllPlayers,
            visibility: LibraryTopVisibility::Controller,
        } => Err(invalid_artifact(
            "library-top-visibility with scope=all_players and visibility=controller is not admitted",
        )),
        StaticActionPermission::LibraryTopVisibility { .. }
        | StaticActionPermission::LookAndPlayOwnLibraryTopLands
        | StaticActionPermission::MayhemOwnLand => Ok(()),
        StaticActionPermission::AdditionalLandPlay { amount: 0, .. } => Err(invalid_artifact(
            "additional-land-play requires a positive amount",
        )),
        StaticActionPermission::AdditionalLandPlay { .. } => Ok(()),
        StaticActionPermission::OpeningHandBattlefield {
            requires_complete_card_program: false,
        } => Err(invalid_artifact(
            "opening-hand-battlefield requires requires_complete_card_program=true",
        )),
        StaticActionPermission::OpeningHandBattlefield {
            requires_complete_card_program: true,
        } => Ok(()),
        StaticActionPermission::LandPlayOwnGraveyard => Ok(()),
        StaticActionPermission::PublicHandVisibility { .. } => Ok(()),
        StaticActionPermission::FixedLibrarySearchRule {
            requires_complete_card_program: false,
            ..
        } => Err(invalid_artifact(
            "library-search-rule requires requires_complete_card_program=true",
        )),
        StaticActionPermission::FixedLibrarySearchRule {
            requires_complete_card_program: true,
            mode,
            player_scope,
            top_count,
        } => match mode {
            LibrarySearchRuleMode::Prohibit => {
                if top_count.is_some() {
                    return Err(invalid_artifact(
                        "library-search-rule prohibit mode requires top_count=null",
                    ));
                }
                Ok(())
            }
            LibrarySearchRuleMode::ProhibitControllerEffect => {
                if player_scope != LibrarySearchPlayerScope::Opponents {
                    return Err(invalid_artifact(
                        "library-search-rule prohibit_controller_effect mode requires player_scope=opponents",
                    ));
                }
                if top_count.is_some() {
                    return Err(invalid_artifact(
                        "library-search-rule prohibit_controller_effect mode requires top_count=null",
                    ));
                }
                Ok(())
            }
            LibrarySearchRuleMode::Top => {
                if player_scope != LibrarySearchPlayerScope::Opponents {
                    return Err(invalid_artifact(
                        "library-search-rule top mode requires player_scope=opponents",
                    ));
                }
                if !top_count.is_some_and(|n| n > 0) {
                    return Err(invalid_artifact(
                        "library-search-rule top mode requires a positive top_count",
                    ));
                }
                Ok(())
            }
        },
        StaticActionPermission::ActivateEquipAtInstant => Ok(()),
        StaticActionPermission::TapManaMultiplier {
            multiplier,
            basic_lands_only,
        } => match (multiplier, basic_lands_only) {
            (2, false) | (3, false) | (3, true) => Ok(()),
            _ => Err(invalid_artifact(
                "unsupported tap-mana multiplier shape (expected 2x all, 3x all, or 3x basic lands)",
            )),
        },
        StaticActionPermission::StaticManaSpending(_) => Ok(()),
    }
}

fn invalid_artifact(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}
