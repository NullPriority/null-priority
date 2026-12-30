//! Authored face-local cast timing and route prices, independent of issued choices.

use serde::{Deserialize, Serialize};

use super::ManaCost;
use crate::game::state::Zone;

/// Registered as a typed sibling of the normal authored spell body.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CastPermission {
    PrintedFlash,
    CannotBeCountered,
    Flashback { mana: ManaCost },
    PrintedPublicZones { zones: Vec<Zone> },
    RestrictedWindow { window: CastRestriction },
}

/// A printed prohibition constrains, but does not grant, ordinary timing.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CastRestriction {
    DeclareAttackers { require_attacked: bool },
    OpponentTurn,
    DuringOpponentUpkeep,
    AfterOpponentUpkeep,
}

impl CastPermission {
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::PrintedPublicZones { zones }
                if !matches!(
                    zones.as_slice(),
                    [Zone::Exile] | [Zone::Graveyard] | [Zone::Exile, Zone::Graveyard]
                ) =>
            {
                Err("Printed public casting needs exact unique public source zones")
            }
            _ => Ok(()),
        }
    }
}

/// Sealed in the committed CostDeclaration by Actions. It is never read from a
/// client reply or a successor object's annotation.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastMethod {
    #[default]
    Printed,
    Flashback,
    WithoutManaCost,
    Overload,
}

impl CastMethod {
    /// Printed uses the historical paid-cost wire.
    pub fn is_printed(&self) -> bool {
        *self == Self::Printed
    }
}
