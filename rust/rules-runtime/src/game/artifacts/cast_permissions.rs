//! Authored face-local cast timing and route prices, independent of issued choices.

use serde::{Deserialize, Serialize};

use super::ManaCost;
use super::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use crate::game::state::Zone;

/// Public eligibility predicate for fixed-mana alternative spell costs.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AlternativeCastCondition {
    #[default]
    Always,
    OpponentLostLife,
    ControllerCastAnotherSpell,
    NotYourTurn,
    YourTurn,
}

/// Registered as a typed sibling of the normal authored spell body.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CastPermission {
    PrintedFlash,
    CannotBeCountered,
    Flashback {
        mana: ManaCost,
    },
    Escape {
        mana: ManaCost,
        exile_other_count: u16,
    },
    Evoke {
        mana: ManaCost,
    },
    Bestow {
        mana: ManaCost,
    },
    Madness {
        mana: ManaCost,
    },
    Spectacle {
        mana: ManaCost,
    },
    Foretell {
        mana: ManaCost,
    },
    Plot {
        mana: ManaCost,
    },
    Warp {
        mana: ManaCost,
    },
    AlternativeFixedMana {
        mana: ManaCost,
        #[serde(default)]
        condition: AlternativeCastCondition,
    },
    PrintedPublicZones {
        zones: Vec<Zone>,
    },
    RestrictedWindow {
        window: CastRestriction,
    },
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
    /// True when this permission grants instant-speed cast timing (Flash).
    pub fn grants_flash_timing(&self) -> bool {
        matches!(self, Self::PrintedFlash)
    }

    /// Return the fixed alternate mana cost carried by this permission, if any.
    pub fn alternate_mana_cost(&self) -> Option<ManaCost> {
        match self {
            Self::Flashback { mana }
            | Self::Escape { mana, .. }
            | Self::Evoke { mana }
            | Self::Bestow { mana }
            | Self::Madness { mana }
            | Self::Spectacle { mana }
            | Self::Foretell { mana }
            | Self::Plot { mana }
            | Self::Warp { mana }
            | Self::AlternativeFixedMana { mana, .. } => Some(*mana),
            Self::PrintedFlash
            | Self::CannotBeCountered
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => None,
        }
    }

    /// Return the matching `CastMethod` for an alternate-cost permission.
    pub fn cast_method(&self) -> Option<CastMethod> {
        match self {
            Self::Flashback { .. } => Some(CastMethod::Flashback),
            Self::Escape { .. } => Some(CastMethod::Escape),
            Self::Evoke { .. } => Some(CastMethod::Evoke),
            Self::Bestow { .. } => Some(CastMethod::Bestow),
            Self::Madness { .. } => Some(CastMethod::Madness),
            Self::Spectacle { .. } => Some(CastMethod::Spectacle),
            Self::Foretell { .. } => Some(CastMethod::Foretell),
            Self::Plot { .. } => Some(CastMethod::Plot),
            Self::Warp { .. } => Some(CastMethod::Warp),
            Self::AlternativeFixedMana { .. } => Some(CastMethod::AlternativeFixedMana),
            Self::PrintedFlash
            | Self::CannotBeCountered
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => None,
        }
    }

    /// True when this permission authorizes casting from the owner's graveyard.
    pub fn is_graveyard_permission(&self) -> bool {
        matches!(self, Self::Flashback { .. } | Self::Escape { .. })
    }

    /// True when this permission belongs to an exile-origin cast lifecycle.
    pub fn is_exile_permission(&self) -> bool {
        matches!(
            self,
            Self::Madness { .. } | Self::Foretell { .. } | Self::Plot { .. }
        )
    }

    /// True when this permission strictly enforces a non-reducible colored-mana floor.
    pub fn requires_colored_floor(&self) -> bool {
        self.alternate_mana_cost().is_some()
    }

    /// Construct and verify the exact Escape graveyard-exile operand (CR 702.138a)
    /// using `SelectedCost::is_escape_graveyard_exile`.
    pub fn escape_exile_term(&self) -> Option<SelectedCost> {
        match self {
            Self::Escape {
                exile_other_count, ..
            } => {
                let term = escape_selected_cost(*exile_other_count);
                term.is_escape_graveyard_exile().then_some(term)
            }
            _ => None,
        }
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Escape {
                exile_other_count, ..
            } => escape_selected_cost(*exile_other_count)
                .validate_escape_exile()
                .map_err(|_| {
                    "Escape requires a positive count of other own graveyard cards to exile"
                }),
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

fn escape_selected_cost(exile_other_count: u16) -> SelectedCost {
    SelectedCost {
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        source_relation: SourceRelation::Another,
        count: exile_other_count,
        predicate: None,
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
    Escape,
    Evoke,
    Bestow,
    Madness,
    Spectacle,
    Foretell,
    Plot,
    Warp,
    AlternativeFixedMana,
    WithoutManaCost,
    Overload,
}

impl CastMethod {
    /// Printed uses the historical paid-cost wire.
    pub fn is_printed(&self) -> bool {
        *self == Self::Printed
    }

    /// True for any printed fixed-mana alternate cost method.
    pub fn is_alternate_mana(&self) -> bool {
        self.is_printed_permission_method() || *self == Self::Overload
    }

    /// True for alternate cast methods authorized strictly by a printed face
    /// permission (never by an external exile `PlayPermission`).
    pub fn is_printed_permission_method(&self) -> bool {
        matches!(
            self,
            Self::Flashback
                | Self::Escape
                | Self::Evoke
                | Self::Bestow
                | Self::Madness
                | Self::Spectacle
                | Self::Foretell
                | Self::Plot
                | Self::Warp
                | Self::AlternativeFixedMana
        )
    }
}
