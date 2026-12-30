//! Immutable, closed mana producers observing a committed paid tap.

use super::ManaBundle;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaRiderSubject {
    Land,
    Forest,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ImmediateManaRider {
    AttachedLand {
        fixed_bundle: ManaBundle,
    },
    AttachedChosenColor {
        subject: ManaRiderSubject,
        amount: u32,
    },
}

impl ImmediateManaRider {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::AttachedLand { fixed_bundle }
                if fixed_bundle.iter().any(|&amount| amount > 0) =>
            {
                Ok(())
            }
            Self::AttachedChosenColor { amount, .. } if *amount > 0 => Ok(()),
            _ => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "immediate mana rider requires positive output",
            )),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn chosen_color_rider_requires_positive_amount() {
        assert!(
            ImmediateManaRider::AttachedChosenColor {
                subject: ManaRiderSubject::Forest,
                amount: 1,
            }
            .validate()
            .is_ok()
        );
        assert!(
            ImmediateManaRider::AttachedChosenColor {
                subject: ManaRiderSubject::Forest,
                amount: 0,
            }
            .validate()
            .is_err()
        );
    }
}
