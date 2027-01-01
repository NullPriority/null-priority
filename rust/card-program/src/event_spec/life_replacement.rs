//! Static life replacement descriptors without live rule collection.

use serde::{Deserialize, Serialize};
use np_game_types::identity::SeatId;
use np_game_types::error::{Error, ErrorCode};

/// Which player's life change a static replacement rule modifies.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeReplacementPlayerScope {
    /// Only the controller of the permanent carrying this replacement rule.
    Controller,
    /// Only opponents of the controller of the permanent carrying this rule.
    Opponent,
    /// Any player.
    Any,
}

impl LifeReplacementPlayerScope {
    /// Returns whether `affected` matches this scope relative to `controller`.
    pub fn matches(self, affected: SeatId, controller: SeatId) -> bool {
        match self {
            Self::Controller => affected == controller,
            Self::Opponent => affected != controller,
            Self::Any => true,
        }
    }
}

/// Static replacement rule modifying life gain or life loss events (CR 614).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LifeReplacementRule {
    /// "If you would gain life, you gain that much life plus `addition` instead."
    GainAdd {
        scope: LifeReplacementPlayerScope,
        addition: u32,
    },
    /// "If you would gain life, you gain `multiplier` times that much life instead"
    /// (with `multiplier == 0` representing "gains no life instead").
    GainMultiply {
        scope: LifeReplacementPlayerScope,
        multiplier: u32,
    },
    /// "If an opponent would gain life, that player loses that much life instead."
    GainToLoss {
        scope: LifeReplacementPlayerScope,
    },
    /// "If an opponent would lose life [during your turn], they lose `multiplier`
    /// times that much life instead."
    LossMultiply {
        scope: LifeReplacementPlayerScope,
        multiplier: u32,
        #[serde(default)]
        during_controller_turn_only: bool,
    },
    /// "You gain life rather than lose life from radiation."
    RadiationLossToGain {
        scope: LifeReplacementPlayerScope,
    },
    /// CR 119.8: "Players / your opponents can't gain life."
    /// Prohibits life gain completely before replacement effects (e.g. Tainted
    /// Remedy, Boon Reflection) can apply.
    GainProhibited {
        scope: LifeReplacementPlayerScope,
    },
    /// CR 119.9: "Your life total can't change. (You can't gain or lose life.
    /// You can't pay any amount of life except 0.)"
    LifeTotalCantChange {
        scope: LifeReplacementPlayerScope,
    },
    /// Alters the life-loss result of damage without changing the damage dealt.
    ControllerDamageLifeFloor,
}

impl LifeReplacementRule {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    /// Reject degenerate no-op replacement parameters at catalog validation time.
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::GainAdd { addition, .. } => {
                if *addition == 0 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "life gain addition replacement must be positive",
                    ));
                }
            }
            Self::GainMultiply { multiplier, .. } => {
                if *multiplier == 1 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "life gain multiplier replacement cannot be 1",
                    ));
                }
            }
            Self::LossMultiply { multiplier, .. } => {
                if *multiplier == 1 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "life loss multiplier replacement cannot be 1",
                    ));
                }
            }
            Self::GainToLoss { .. }
            | Self::RadiationLossToGain { .. }
            | Self::GainProhibited { .. }
            | Self::LifeTotalCantChange { .. }
            | Self::ControllerDamageLifeFloor => {}
        }
        Ok(())
    }
}
