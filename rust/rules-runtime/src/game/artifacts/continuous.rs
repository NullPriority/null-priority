//! Immutable descriptors for currently admitted continuous characteristics.

use serde::{Deserialize, Serialize};

use super::object_predicate::{ControllerRelation, ObjectPredicate};
use super::protection::ProtectionQuality;
use super::quantity::{
    ConditionSubject, PublicCondition, QuantityModifier, QueryDomain, QueryReduction,
    is_creature_predicate,
};
use super::{AbilityId, CardType, ManaColor};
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
    SoulbondPair { predicate: ObjectPredicate },
    SourceRingBearerObject { predicate: ObjectPredicate },
    SourceControlledAuraRecipient { predicate: ObjectPredicate },
    SourceBlockCounterpartObject { predicate: ObjectPredicate },
    SourceCounterPlacementRecipient { predicate: ObjectPredicate },
    SourceAttackHistoryRecipient { predicate: ObjectPredicate },
    SourceNamedLandRecipient { predicate: ObjectPredicate },
}

/// An exact attachment's earlier type, color, ability, and base-stat edit.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AttachedFormChange {
    CreatureForm {
        subtype: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        color: Option<ManaColor>,
        base_power: i32,
        base_toughness: i32,
    },
    AddCreatureSubtype {
        subtype: String,
    },
}

impl AttachedFormChange {
    fn validate(&self) -> Result<(), Error> {
        let subtype = match self {
            Self::CreatureForm { subtype, color, .. } if *color != Some(ManaColor::Colorless) => {
                subtype
            }
            Self::AddCreatureSubtype { subtype } => subtype,
            _ => {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "invalid attached color setting",
                ));
            }
        };
        if subtype.trim().is_empty() || subtype != &subtype.to_ascii_lowercase() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "invalid attached creature subtype",
            ));
        }
        Ok(())
    }
}

impl RecipientBinding {
    pub fn predicate(&self) -> &ObjectPredicate {
        match self {
            Self::Battlefield { predicate }
            | Self::BattlefieldOfChosenColor { predicate }
            | Self::AttachedObject { predicate }
            | Self::SourceObject { predicate }
            | Self::SoulbondPair { predicate }
            | Self::SourceRingBearerObject { predicate }
            | Self::SourceControlledAuraRecipient { predicate }
            | Self::SourceBlockCounterpartObject { predicate }
            | Self::SourceCounterPlacementRecipient { predicate }
            | Self::SourceAttackHistoryRecipient { predicate }
            | Self::SourceNamedLandRecipient { predicate } => predicate,
        }
    }

    pub fn requires_v6(&self) -> bool {
        matches!(self, Self::SoulbondPair { .. }) || self.requires_relationship_index()
    }

    /// True when recipient membership depends on a live relationship index
    /// rather than characteristics alone.
    pub fn requires_relationship_index(&self) -> bool {
        matches!(
            self,
            Self::SourceRingBearerObject { .. }
                | Self::SourceControlledAuraRecipient { .. }
                | Self::SourceBlockCounterpartObject { .. }
                | Self::SourceCounterPlacementRecipient { .. }
                | Self::SourceAttackHistoryRecipient { .. }
                | Self::SourceNamedLandRecipient { .. }
        )
    }

    /// Structural fail-closed validation independent of catalog version.
    pub fn validate_structure(&self) -> Result<(), Error> {
        let predicate = self.predicate();
        predicate.validate()?;
        if self.requires_relationship_index() && predicate.zones.as_slice() != [Zone::Battlefield] {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "relationship-scoped continuous recipient must target the battlefield",
            ));
        }
        match self {
            Self::SourceRingBearerObject { predicate }
            | Self::SourceBlockCounterpartObject { predicate } => {
                if !is_creature_predicate(predicate) {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "creature relationship recipient must restrict to creatures",
                    ));
                }
            }
            Self::SourceNamedLandRecipient { predicate } => {
                if !predicate.types_all.contains(&CardType::Land)
                    && predicate.types_any.as_slice() != [CardType::Land]
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "named land recipient must restrict to lands",
                    ));
                }
            }
            Self::Battlefield { .. }
            | Self::BattlefieldOfChosenColor { .. }
            | Self::AttachedObject { .. }
            | Self::SourceObject { .. }
            | Self::SoulbondPair { .. }
            | Self::SourceControlledAuraRecipient { .. }
            | Self::SourceCounterPlacementRecipient { .. }
            | Self::SourceAttackHistoryRecipient { .. } => {}
        }
        Ok(())
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if self.requires_v6() && schema_version < 6 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "relationship-scoped recipient requires schema-v6",
            ));
        }
        self.validate_structure()
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EquipGrant {
    pub recipients: ObjectPredicate,
    pub condition: PublicCondition,
    pub ability: AbilityId,
}

impl EquipGrant {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        let controlled_artifacts = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        };
        let controlled_equipment = ObjectPredicate {
            subtypes_any: vec!["equipment".into()],
            ..controlled_artifacts.clone()
        };
        self.condition.validate()?;
        if schema_version < 6 || self.ability.is_empty() || self.recipients != controlled_equipment
            || !matches!(&self.condition, PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source, quantity, minimum
            } if *minimum > 0 && quantity.domain == QueryDomain::Battlefield
                && quantity.reduction == QueryReduction::Count && quantity.predicate == controlled_artifacts)
        {
            return Err(Error::new(ErrorCode::InvalidArtifact, "unsupported current Equipment grant scope"));
        }
        Ok(())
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

    pub fn requires_v6(&self) -> bool {
        self.modifier.requires_v6() || self.recipients.requires_v6()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let RecipientBinding::SoulbondPair { predicate } = &self.recipients {
            let exact = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            if predicate != &exact {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "paired characteristic grant must address both exact creatures",
                ));
            }
        }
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
        self.recipients.validate_structure()?;
        if self.recipients.requires_relationship_index() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "relationship-scoped continuous recipient requires a live relationship index",
            ));
        }
        let predicate = self.recipients.predicate();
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
        if (fixed_stats || quantified || restricted) && !is_creature_predicate(predicate) {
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub form: Option<AttachedFormChange>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub hexproof_from: Vec<ManaColor>,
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

    pub fn requires_v6(&self) -> bool {
        self.base.requires_v6()
            || self.form.is_some()
            || !self.hexproof_from.is_empty()
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v6)
            || self
                .quantity
                .as_ref()
                .is_some_and(|modifier| modifier.quantity.requires_v6())
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if matches!(self.base.recipients, RecipientBinding::SoulbondPair { .. }) {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "paired modifiers admit only fixed stats and keyword grants",
            ));
        }
        if self.condition.is_none()
            && self.quantity.is_none()
            && self.protection.is_empty()
            && self.declaration_rules.is_empty()
            && self.form.is_none()
            && self.hexproof_from.is_empty()
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "qualified modifier has no qualifier",
            ));
        }
        self.base.validate_inner(
            self.quantity.is_some(),
            !self.protection.is_empty() || !self.hexproof_from.is_empty(),
            !self.declaration_rules.is_empty() || self.form.is_some(),
        )?;
        if self.requires_v6() && schema_version < 6 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "qualified effect requires schema-v6",
            ));
        }
        if let Some(form) = &self.form {
            if !matches!(
                self.base.recipients,
                RecipientBinding::AttachedObject { .. }
            ) || self.condition.is_some()
                || self.quantity.is_some()
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "earlier form needs an unconditional exact attachment",
                ));
            }
            form.validate()?;
        }
        for (index, color) in self.hexproof_from.iter().enumerate() {
            if *color == ManaColor::Colorless || self.hexproof_from[..index].contains(color) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "invalid color-qualified hexproof grant",
                ));
            }
        }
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
