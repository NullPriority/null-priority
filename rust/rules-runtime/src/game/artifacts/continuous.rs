//! Immutable descriptors for currently admitted continuous characteristics.

use serde::{Deserialize, Serialize};

use super::CardType;
use super::object_predicate::{ControllerRelation, ObjectPredicate};
use super::quantity::{PublicCondition, QuantityModifier};
use crate::game::layers::{Modifier, RecipientSelector, StaticModifier};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientBinding {
    Battlefield { predicate: ObjectPredicate },
    AttachedObject { predicate: ObjectPredicate },
    SourceObject { predicate: ObjectPredicate },
}

impl RecipientBinding {
    pub fn predicate(&self) -> &ObjectPredicate {
        match self {
            Self::Battlefield { predicate }
            | Self::AttachedObject { predicate }
            | Self::SourceObject { predicate } => predicate,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousModifier {
    pub recipients: RecipientBinding,
    pub modifier: Modifier,
}

impl ContinuousModifier {
    pub fn validate(&self) -> Result<(), Error> {
        if matches!(self.recipients, RecipientBinding::SourceObject { .. }) {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "source recipient requires a qualified continuous modifier",
            ));
        }
        self.validate_inner(false)
    }

    fn validate_inner(&self, quantified: bool) -> Result<(), Error> {
        let predicate = self.recipients.predicate();
        predicate.validate()?;
        let fixed_stats = self.modifier.power != 0 || self.modifier.toughness != 0;
        let empty_base = !fixed_stats && self.modifier.keywords.is_empty();
        if !(self.modifier.is_valid() || quantified && empty_base)
            || predicate.zones.as_slice() != [Zone::Battlefield]
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "malformed modifier or continuous recipient zone",
            ));
        }
        if predicate.power.is_some() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "live continuous recipients cannot depend on completed power in this profile",
            ));
        }
        if (fixed_stats || quantified)
            && !predicate.types_all.contains(&CardType::Creature)
            && predicate.types_any.as_slice() != [CardType::Creature]
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "continuous P/T modifier requires a creature receiver",
            ));
        }
        Ok(())
    }
}

/// V3 continuous source with an earlier-stage guard or checked additive count.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedContinuousModifier {
    pub base: ContinuousModifier,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<PublicCondition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quantity: Option<QuantityModifier>,
}

impl QualifiedContinuousModifier {
    pub fn validate(&self) -> Result<(), Error> {
        if self.condition.is_none() && self.quantity.is_none() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "qualified modifier has no qualifier",
            ));
        }
        self.base.validate_inner(self.quantity.is_some())?;
        if let Some(condition) = &self.condition {
            condition.validate()?;
        }
        if let Some(quantity) = &self.quantity {
            quantity.validate()?;
        }
        Ok(())
    }
}

/// Called only after verification of the original V1 wire and digest.
impl From<StaticModifier> for ContinuousModifier {
    fn from(legacy: StaticModifier) -> Self {
        let (controller, exclude_source) = match legacy.selector {
            RecipientSelector::ControlledCreatures => {
                (ControllerRelation::ContextController, false)
            }
            RecipientSelector::OtherControlledCreatures => {
                (ControllerRelation::ContextController, true)
            }
            RecipientSelector::AllCreatures => (ControllerRelation::Any, false),
        };
        Self {
            recipients: RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller,
                    types_all: vec![CardType::Creature],
                    exclude_source,
                    ..ObjectPredicate::default()
                },
            },
            modifier: legacy.modifier,
        }
    }
}
