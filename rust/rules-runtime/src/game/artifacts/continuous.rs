//! Immutable descriptors for currently admitted continuous characteristics.

use serde::{Deserialize, Serialize};

use super::CardType;
use super::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::layers::{Modifier, RecipientSelector, StaticModifier};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientBinding {
    Battlefield { predicate: ObjectPredicate },
    AttachedObject { predicate: ObjectPredicate },
}

impl RecipientBinding {
    pub fn predicate(&self) -> &ObjectPredicate {
        match self {
            Self::Battlefield { predicate } | Self::AttachedObject { predicate } => predicate,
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
        let predicate = self.recipients.predicate();
        predicate.validate()?;
        if !self.modifier.is_valid() || predicate.zones.as_slice() != [Zone::Battlefield] {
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
        if (self.modifier.power != 0 || self.modifier.toughness != 0)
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
                    types_any: Vec::new(),
                    subtypes_any: Vec::new(),
                    colors_all: Vec::new(),
                    legendary: None,
                    power: None,
                    exclude_source,
                },
            },
            modifier: legacy.modifier,
        }
    }
}
