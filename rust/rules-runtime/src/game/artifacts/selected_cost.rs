//! Authored payer, zone, cardinality and type for a selected object price.

use super::ObjectPredicate;
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelectedOperation {
    Sacrifice,
    Discard,
    Tap,
    Exile,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PayerAccess {
    ControlledBattlefield,
    OwnHand,
    OwnGraveyard,
}

impl PayerAccess {
    pub fn zone(self) -> Zone {
        match self {
            Self::ControlledBattlefield => Zone::Battlefield,
            Self::OwnHand => Zone::Hand,
            Self::OwnGraveyard => Zone::Graveyard,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceRelation {
    Eligible,
    Another,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SelectedCost {
    pub operation: SelectedOperation,
    pub access: PayerAccess,
    pub source_relation: SourceRelation,
    pub count: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub predicate: Option<ObjectPredicate>,
}

impl SelectedCost {
    pub fn validate(&self) -> Result<(), Error> {
        let legal = matches!(
            (self.operation, self.access),
            (
                SelectedOperation::Sacrifice | SelectedOperation::Tap,
                PayerAccess::ControlledBattlefield
            ) | (SelectedOperation::Discard, PayerAccess::OwnHand)
                | (SelectedOperation::Exile, PayerAccess::OwnGraveyard)
        );
        if !legal || self.count == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Invalid selected cost payer, action or count",
            ));
        }
        if let Some(predicate) = &self.predicate {
            predicate.validate()?;
            if predicate.zones != [self.access.zone()]
                || predicate.controller != super::ControllerRelation::Any
                || predicate.exclude_source
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Selected cost predicate changes its scoped payer or source",
                ));
            }
        }
        Ok(())
    }

    /// True only for an exact Escape graveyard-exile operand: exile a positive
    /// count of other unfiltered cards from the payer's own graveyard.
    pub fn is_escape_graveyard_exile(&self) -> bool {
        self.operation == SelectedOperation::Exile
            && self.access == PayerAccess::OwnGraveyard
            && self.source_relation == SourceRelation::Another
            && self.count > 0
            && self.predicate.is_none()
    }

    /// Fail-closed validator for Escape's "exile N other cards from your
    /// graveyard" alternate additional cost.
    pub fn validate_escape_exile(&self) -> Result<(), Error> {
        self.validate()?;
        if !self.is_escape_graveyard_exile() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Escape graveyard cost requires exiling a positive count of other own graveyard cards",
            ));
        }
        Ok(())
    }
}
