//! Immutable descriptors for currently admitted continuous characteristics.

use serde::{Deserialize, Serialize};

use super::CardType;
use super::object_predicate::{ControllerRelation, ObjectPredicate};
use super::protection::ProtectionQuality;
use super::quantity::{PublicCondition, QuantityModifier};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::layers::{Modifier, RecipientSelector, StaticModifier};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientBinding {
    Battlefield { predicate: ObjectPredicate },
    BattlefieldOfChosenColor { predicate: ObjectPredicate },
    AttachedObject { predicate: ObjectPredicate },
    SourceObject { predicate: ObjectPredicate },
}

impl RecipientBinding {
    pub fn predicate(&self) -> &ObjectPredicate {
        match self {
            Self::Battlefield { predicate }
            | Self::BattlefieldOfChosenColor { predicate }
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
    pub fn requires_v4(&self) -> bool {
        self.recipients.predicate().requires_v4() || self.modifier.requires_v4()
    }

    pub fn requires_v5(&self) -> bool {
        matches!(
            self.recipients,
            RecipientBinding::BattlefieldOfChosenColor { .. }
        ) || self.recipients.predicate().requires_v5()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if matches!(self.recipients, RecipientBinding::SourceObject { .. }) {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "source recipient requires a qualified continuous modifier",
            ));
        }
        self.validate_inner(false, false, false)
    }

    fn validate_inner(
        &self,
        quantified: bool,
        protected: bool,
        restricted: bool,
    ) -> Result<(), Error> {
        let predicate = self.recipients.predicate();
        predicate.validate()?;
        let fixed_stats = self.modifier.power != 0 || self.modifier.toughness != 0;
        if !(self.modifier.is_valid()
            || (quantified || protected || restricted) && self.modifier.is_empty())
            || predicate.zones.as_slice() != [Zone::Battlefield]
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "malformed modifier or continuous recipient zone",
            ));
        }
        if predicate.needs_completed_facts() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "live continuous recipients cannot depend on completed characteristics",
            ));
        }
        if (fixed_stats || quantified || restricted)
            && !predicate.types_all.contains(&CardType::Creature)
            && predicate.types_any.as_slice() != [CardType::Creature]
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "continuous stats and declaration rules require a creature receiver",
            ));
        }
        Ok(())
    }
}

/// Continuous source with an earlier-stage guard, checked additive count, or fixed protection.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QualifiedContinuousModifier {
    pub base: ContinuousModifier,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<PublicCondition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quantity: Option<QuantityModifier>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection: Vec<ProtectionQuality>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declaration_rules: Vec<DeclarationRestriction>,
}

impl QualifiedContinuousModifier {
    pub fn requires_v4(&self) -> bool {
        self.base.requires_v4()
            || !self.protection.is_empty()
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v4)
            || self
                .quantity
                .as_ref()
                .is_some_and(|quantity| quantity.quantity.requires_v4())
    }

    pub fn requires_v5(&self) -> bool {
        self.base.requires_v5()
            || !self.declaration_rules.is_empty()
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v5)
            || self
                .quantity
                .as_ref()
                .is_some_and(|modifier| modifier.quantity.requires_v5())
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if self.condition.is_none()
            && self.quantity.is_none()
            && self.protection.is_empty()
            && self.declaration_rules.is_empty()
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "qualified modifier has no qualifier",
            ));
        }
        self.base.validate_inner(
            self.quantity.is_some(),
            !self.protection.is_empty(),
            !self.declaration_rules.is_empty(),
        )?;
        if let Some(condition) = &self.condition {
            condition.validate()?;
        }
        if let Some(quantity) = &self.quantity {
            quantity.validate()?;
        }
        validate_protection_grants(&self.protection)?;
        for (index, rule) in self.declaration_rules.iter().enumerate() {
            rule.validate(schema_version)?;
            if self.declaration_rules[..index].contains(rule) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "duplicate continuous declaration restriction",
                ));
            }
        }
        Ok(())
    }
}

fn validate_protection_grants(qualities: &[ProtectionQuality]) -> Result<(), Error> {
    for (index, quality) in qualities.iter().enumerate() {
        quality.validate()?;
        if qualities[..index].contains(quality) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "duplicate protection quality",
            ));
        }
    }
    Ok(())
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
