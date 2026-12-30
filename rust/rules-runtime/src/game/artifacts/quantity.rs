//! Closed amount operands and stable public conditions shared by mechanics.

use serde::{Deserialize, Serialize};

use super::cost::CostSlotId;
use super::{CardType, ObjectPredicate};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EffectiveStat {
    Power,
    Toughness,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ObjectRead {
    Current,
    CurrentOrDeparture,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum QueryDomain {
    Battlefield,
    AttachedToSource,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum QueryReduction {
    Count,
    Maximum(EffectiveStat),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QueryQuantity {
    pub domain: QueryDomain,
    pub predicate: ObjectPredicate,
    pub reduction: QueryReduction,
}

impl QueryQuantity {
    pub fn validate(&self) -> Result<(), Error> {
        self.predicate.validate()?;
        if self.predicate.zones.as_slice() != [Zone::Battlefield] {
            return Err(unsupported(
                "quantity requires an explicit battlefield predicate",
            ));
        }
        if self.domain == QueryDomain::AttachedToSource
            && (self.predicate.exclude_source || self.reduction != QueryReduction::Count)
        {
            return Err(unsupported(
                "attached quantity requires an unexcluded object count",
            ));
        }
        if matches!(self.reduction, QueryReduction::Maximum(_))
            && !self.predicate.types_all.contains(&CardType::Creature)
            && self.predicate.types_any.as_slice() != [CardType::Creature]
        {
            return Err(unsupported("stat maximum requires a creature collection"));
        }
        Ok(())
    }

    pub fn needs_completed_stats(&self) -> bool {
        self.predicate.power.is_some() || matches!(self.reduction, QueryReduction::Maximum(_))
    }

    pub fn validate_stable(&self) -> Result<(), Error> {
        self.validate()?;
        if self.needs_completed_stats() {
            return Err(unsupported("stable quantity cannot read completed P/T"));
        }
        Ok(())
    }

    pub fn can_seal_attachment_count(&self) -> bool {
        self.domain == QueryDomain::AttachedToSource
            && self.reduction == QueryReduction::Count
            && !self.predicate.exclude_source
            && !self.needs_completed_stats()
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum BoundAmountRef {
    PaidObject {
        slot: CostSlotId,
        characteristic: EffectiveStat,
    },
    AnnouncedX,
    CommittedCastManaValue,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum AmountExpr {
    Fixed(i32),
    SourceStat {
        characteristic: EffectiveStat,
        read: ObjectRead,
    },
    PublicQuery {
        quantity: QueryQuantity,
        read: ObjectRead,
    },
    Captured(BoundAmountRef),
}

impl AmountExpr {
    /// Instruction owners additionally authorize the source or receipt in context.
    pub fn validate(&self) -> Result<(), Error> {
        if let Self::PublicQuery { quantity, read } = self {
            quantity.validate()?;
            if *read == ObjectRead::CurrentOrDeparture && !quantity.can_seal_attachment_count() {
                return Err(unsupported(
                    "only a stable attached count can read a departure quantity",
                ));
            }
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ConditionSubject {
    Source,
    Recipient,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicCondition {
    ObjectMatches {
        subject: ConditionSubject,
        predicate: ObjectPredicate,
    },
    QuantityAtLeast {
        subject: ConditionSubject,
        quantity: QueryQuantity,
        minimum: i32,
    },
}

impl PublicCondition {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::ObjectMatches { predicate, .. } => {
                predicate.validate()?;
                if predicate.zones.as_slice() != [Zone::Battlefield] || predicate.power.is_some() {
                    return Err(unsupported(
                        "stable condition requires earlier battlefield facts",
                    ));
                }
            }
            Self::QuantityAtLeast {
                subject,
                quantity,
                minimum,
            } => {
                quantity.validate_stable()?;
                if *minimum < 0
                    || (*subject == ConditionSubject::Recipient
                        && quantity.domain != QueryDomain::AttachedToSource)
                {
                    return Err(unsupported("unrepresented public quantity condition"));
                }
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DefinedStat {
    pub characteristic: EffectiveStat,
    pub quantity: QueryQuantity,
}

impl DefinedStat {
    pub fn validate(&self) -> Result<(), Error> {
        self.quantity.validate_stable()?;
        if self.quantity.domain != QueryDomain::Battlefield {
            return Err(unsupported(
                "characteristic definition requires a stable battlefield collection",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuantityModifier {
    pub quantity: QueryQuantity,
    pub power_per: i32,
    pub toughness_per: i32,
}

impl QuantityModifier {
    pub fn validate(&self) -> Result<(), Error> {
        self.quantity.validate_stable()?;
        if self.power_per == 0 && self.toughness_per == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "quantity modifier changes no stat",
            ));
        }
        Ok(())
    }
}

fn unsupported(detail: &'static str) -> Error {
    Error::new(ErrorCode::UnsupportedCapability, detail)
}
