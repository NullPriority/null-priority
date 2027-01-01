//! Authored payer, zone, cardinality and type for a selected object price.

use super::ObjectPredicate;
use np_game_types::error::{Error, ErrorCode};
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelectedOperation {
    Sacrifice,
    Discard,
    Tap,
    Exile,
    ReturnToOwnerHand,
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

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceRelation {
    #[default]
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

/// Checked total selected-object count across a slice of `SelectedCost` terms.
pub fn checked_total_selected_count(costs: &[SelectedCost]) -> Result<u32, Error> {
    costs.iter().try_fold(0u32, |total, cost| {
        total.checked_add(u32::from(cost.count)).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Selected cost total count overflow",
            )
        })
    })
}

impl SelectedCost {
    pub fn sacrifice(
        count: u16,
        source_relation: SourceRelation,
        predicate: Option<ObjectPredicate>,
    ) -> Self {
        Self {
            operation: SelectedOperation::Sacrifice,
            access: PayerAccess::ControlledBattlefield,
            source_relation,
            count,
            predicate,
        }
    }

    pub fn tap_other(predicate: Option<ObjectPredicate>) -> Self {
        Self {
            operation: SelectedOperation::Tap,
            access: PayerAccess::ControlledBattlefield,
            source_relation: SourceRelation::Another,
            count: 1,
            predicate,
        }
    }

    pub fn tap_multiple(
        count: u16,
        source_relation: SourceRelation,
        predicate: Option<ObjectPredicate>,
    ) -> Self {
        Self {
            operation: SelectedOperation::Tap,
            access: PayerAccess::ControlledBattlefield,
            source_relation,
            count,
            predicate,
        }
    }

    pub fn exile_from_graveyard(
        count: u16,
        source_relation: SourceRelation,
        predicate: Option<ObjectPredicate>,
    ) -> Self {
        Self {
            operation: SelectedOperation::Exile,
            access: PayerAccess::OwnGraveyard,
            source_relation,
            count,
            predicate,
        }
    }

    pub fn discard_multiple(
        count: u16,
        source_relation: SourceRelation,
        predicate: Option<ObjectPredicate>,
    ) -> Self {
        Self {
            operation: SelectedOperation::Discard,
            access: PayerAccess::OwnHand,
            source_relation,
            count,
            predicate,
        }
    }

    pub const fn is_tap_other(&self) -> bool {
        matches!(self.operation, SelectedOperation::Tap)
            && matches!(self.access, PayerAccess::ControlledBattlefield)
            && matches!(self.source_relation, SourceRelation::Another)
            && self.count == 1
    }

    pub const fn is_tap_multiple(&self) -> bool {
        matches!(self.operation, SelectedOperation::Tap)
            && matches!(self.access, PayerAccess::ControlledBattlefield)
            && self.count >= 2
    }

    pub const fn is_exile_from_graveyard(&self) -> bool {
        matches!(self.operation, SelectedOperation::Exile)
            && matches!(self.access, PayerAccess::OwnGraveyard)
            && self.count > 0
    }

    pub const fn is_discard_multiple(&self) -> bool {
        matches!(self.operation, SelectedOperation::Discard)
            && matches!(self.access, PayerAccess::OwnHand)
            && self.count >= 2
    }

    pub const fn is_sacrifice(&self) -> bool {
        matches!(self.operation, SelectedOperation::Sacrifice)
            && matches!(self.access, PayerAccess::ControlledBattlefield)
            && self.count > 0
    }

    pub const fn is_discard(&self) -> bool {
        matches!(self.operation, SelectedOperation::Discard)
            && matches!(self.access, PayerAccess::OwnHand)
            && self.count > 0
    }

    pub const fn requires_tap(&self) -> bool {
        matches!(self.operation, SelectedOperation::Tap)
    }

    pub const fn is_zone_departure(&self) -> bool {
        !matches!(self.operation, SelectedOperation::Tap)
    }

    pub const fn forbids_source(&self) -> bool {
        matches!(self.source_relation, SourceRelation::Another)
    }

    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn expected_zone(&self) -> Zone {
        self.access.zone()
    }

    pub fn validate_candidate_count(&self, available: usize) -> Result<(), Error> {
        if available < usize::from(self.count) {
            return Err(Error::new(
                ErrorCode::IllegalAction,
                "Not enough eligible objects to pay selected cost",
            ));
        }
        Ok(())
    }

    pub fn validate_choice_count(&self, chosen: usize) -> Result<(), Error> {
        if chosen != usize::from(self.count) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Selected cost choice count does not match authored cardinality",
            ));
        }
        Ok(())
    }

    pub fn validate_source_relation(
        &self,
        chosen: np_game_types::identity::ObjectId,
        announced_source: np_game_types::identity::ObjectId,
    ) -> Result<(), Error> {
        if self.forbids_source() && chosen == announced_source {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Selected cost requires an object other than the source",
            ));
        }
        Ok(())
    }

    pub fn validate(&self) -> Result<(), Error> {
        let legal = matches!(
            (self.operation, self.access),
            (
                SelectedOperation::Sacrifice
                    | SelectedOperation::Tap
                    | SelectedOperation::ReturnToOwnerHand,
                PayerAccess::ControlledBattlefield
            ) | (SelectedOperation::Discard, PayerAccess::OwnHand)
                | (
                    SelectedOperation::Exile,
                    PayerAccess::ControlledBattlefield
                        | PayerAccess::OwnGraveyard
                        | PayerAccess::OwnHand
                )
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::CardType;

    #[test]
    fn widened_selected_cost_constructors_validate_and_classify() {
        let tap_other = SelectedCost::tap_other(Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }));
        assert!(tap_other.is_tap_other());
        assert!(!tap_other.is_tap_multiple());
        assert!(tap_other.validate().is_ok());

        let tap_multi = SelectedCost::tap_multiple(3, SourceRelation::Eligible, None);
        assert!(tap_multi.is_tap_multiple());
        assert!(tap_multi.validate().is_ok());

        let exile_gy = SelectedCost::exile_from_graveyard(4, SourceRelation::Another, None);
        assert!(exile_gy.is_exile_from_graveyard());
        assert!(exile_gy.is_escape_graveyard_exile());
        assert!(exile_gy.validate_escape_exile().is_ok());

        let discard_multi = SelectedCost::discard_multiple(2, SourceRelation::Another, None);
        assert!(discard_multi.is_discard_multiple());
        assert!(discard_multi.validate().is_ok());

        assert_eq!(
            checked_total_selected_count(&[tap_other, tap_multi, exile_gy, discard_multi]).unwrap(),
            10
        );

        assert!(
            SelectedCost::tap_multiple(0, SourceRelation::Eligible, None)
                .validate()
                .is_err()
        );
        assert!(
            SelectedCost::discard_multiple(0, SourceRelation::Eligible, None)
                .validate()
                .is_err()
        );
        assert!(
            SelectedCost::exile_from_graveyard(1, SourceRelation::Eligible, None)
                .validate_escape_exile()
                .is_err()
        );
        let tap_helper = SelectedCost::tap_other(None);
        assert!(tap_helper.requires_tap());
        assert!(!tap_helper.is_zone_departure());
        assert!(tap_helper.forbids_source());
        assert!(tap_helper.requires_v6());
        assert_eq!(tap_helper.expected_zone(), Zone::Battlefield);
        assert!(tap_helper.validate_candidate_count(1).is_ok());
        assert!(tap_helper.validate_candidate_count(0).is_err());
        assert!(tap_helper.validate_choice_count(1).is_ok());
        assert!(tap_helper.validate_choice_count(2).is_err());
        assert!(
            tap_helper
                .validate_source_relation(
                    np_game_types::identity::ObjectId(2),
                    np_game_types::identity::ObjectId(1),
                )
                .is_ok()
        );
        assert!(
            tap_helper
                .validate_source_relation(
                    np_game_types::identity::ObjectId(1),
                    np_game_types::identity::ObjectId(1),
                )
                .is_err()
        );
    }

    #[test]
    fn exile_from_hand_and_return_to_owner_hand_validate() {
        let exile_hand = SelectedCost {
            operation: SelectedOperation::Exile,
            access: PayerAccess::OwnHand,
            source_relation: SourceRelation::Eligible,
            count: 1,
            predicate: None,
        };
        assert!(exile_hand.validate().is_ok());
        assert!(!exile_hand.is_exile_from_graveyard());
        assert!(!exile_hand.is_escape_graveyard_exile());
        assert!(exile_hand.is_zone_departure());

        let exile_bf = SelectedCost {
            access: PayerAccess::ControlledBattlefield,
            ..exile_hand.clone()
        };
        assert!(exile_bf.validate().is_ok());
        assert!(exile_bf.requires_v6());
        assert!(exile_bf.is_zone_departure());
        assert_eq!(exile_bf.expected_zone(), Zone::Battlefield);

        let return_land = SelectedCost {
            operation: SelectedOperation::ReturnToOwnerHand,
            access: PayerAccess::ControlledBattlefield,
            source_relation: SourceRelation::Eligible,
            count: 1,
            predicate: None,
        };
        assert!(return_land.validate().is_ok());
        assert!(!return_land.requires_tap());
        assert!(return_land.is_zone_departure());
        assert_eq!(return_land.expected_zone(), Zone::Battlefield);

        let return_hand = SelectedCost {
            access: PayerAccess::OwnHand,
            ..return_land
        };
        assert!(return_hand.validate().is_err());
    }
}
