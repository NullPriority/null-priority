//! Closed activation prerequisites and authenticated counter payment data.

use super::quantity::PublicCondition;
use super::{CounterKind, ManaCost};
use crate::game::events::EventId;
use crate::game::state::ObjectRef;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationRequirements {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<PublicCondition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_counter: Option<SourceCounterCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub limit: Option<ActivationUseLimit>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub price_options: Vec<ActivationPriceOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment: Option<AttachmentActivation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_self_damage: Option<u32>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationUseLimit {
    OncePerTurn,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentActivation {
    Equip,
    ReconfigureAttach,
    ReconfigureUnattach,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct PriceOptionId(pub u16);

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationPriceOption {
    pub id: PriceOptionId,
    pub mana: ManaCost,
    pub life: u32,
    pub snow: u16,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidActivationPrice {
    pub option: PriceOptionId,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub life_payment: Option<EventId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceCounterCost {
    pub counter: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidCounterCost {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
    pub removal: EventId,
}

impl ActivationRequirements {
    pub fn is_empty(&self) -> bool {
        self.condition.is_none() && self.source_counter.is_none() && !self.requires_v6()
    }

    pub fn requires_v6(&self) -> bool {
        self.limit.is_some()
            || !self.price_options.is_empty()
            || self.attachment.is_some()
            || self.mana_self_damage.is_some()
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v6)
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let Some(condition) = &self.condition {
            condition.validate()?;
        }
        if self.source_counter.is_some_and(|cost| cost.amount == 0)
            || self.mana_self_damage == Some(0)
            || self
                .price_options
                .iter()
                .enumerate()
                .any(|(ordinal, option)| ordinal != usize::from(option.id.0))
            || self.price_options.iter().any(|option| {
                option.mana.colored == [0; 6]
                    && option.mana.generic == 0
                    && option.life == 0
                    && option.snow == 0
            })
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Invalid source counter, mana result or alternate price ordinal",
            ));
        }
        for (index, left) in self.price_options.iter().enumerate() {
            if self.price_options[index + 1..].iter().any(|right| {
                left.mana == right.mana && left.life == right.life && left.snow == right.snow
            }) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Duplicate activation price option",
                ));
            }
        }
        if self.attachment.is_some() && self.mana_self_damage.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Attachment activation cannot deal mana self-damage",
            ));
        }
        if matches!(
            self.attachment,
            Some(AttachmentActivation::ReconfigureAttach | AttachmentActivation::ReconfigureUnattach)
        ) && (!self.price_options.is_empty() || self.source_counter.is_some())
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Reconfigure activation does not accept alternate prices or source counter costs",
            ));
        }
        // Catalog also validates the shared PublicCondition ingredients and
        // admits only the observed condition or source-cost profiles.
        Ok(())
    }
}
