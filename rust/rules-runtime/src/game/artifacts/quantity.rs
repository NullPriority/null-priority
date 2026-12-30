//! Closed amount operands and stable public conditions shared by mechanics.

use serde::{Deserialize, Serialize};

use super::cost::CostSlotId;
use super::instruction::CounterKind;
use super::{CardType, ManaColor, ObjectPredicate};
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
    ControllerHandCount,
    ControllerDevotion(ManaColor),
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum QueryReduction {
    Count,
    Maximum(EffectiveStat),
    MaximumNameCount,
    Sum(EffectiveStat),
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
        if let QueryDomain::ControllerDevotion(color) = self.domain {
            let unfiltered = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            };
            return if color != ManaColor::Colorless
                && self.reduction == QueryReduction::Count
                && self.predicate == unfiltered
            {
                Ok(())
            } else {
                Err(unsupported(
                    "devotion requires one actual color and all controlled permanents",
                ))
            };
        }
        if self.domain == QueryDomain::ControllerHandCount {
            let unfiltered = ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            };
            return if self.reduction == QueryReduction::Count && self.predicate == unfiltered {
                Ok(())
            } else {
                Err(unsupported(
                    "hand quantity admits only an unfiltered controller hand count",
                ))
            };
        }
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
        if matches!(
            self.reduction,
            QueryReduction::Maximum(_) | QueryReduction::Sum(_)
        ) && !self.predicate.types_all.contains(&CardType::Creature)
            && self.predicate.types_any.as_slice() != [CardType::Creature]
        {
            return Err(unsupported("stat reduction requires a creature collection"));
        }
        Ok(())
    }

    pub fn requires_v4(&self) -> bool {
        self.domain == QueryDomain::ControllerHandCount
            || matches!(self.reduction, QueryReduction::Sum(_))
            || self.predicate.requires_v4()
    }

    pub fn requires_v5(&self) -> bool {
        self.reduction == QueryReduction::MaximumNameCount || self.predicate.requires_v5()
    }

    pub fn requires_v6(&self) -> bool {
        matches!(self.domain, QueryDomain::ControllerDevotion(_))
    }

    pub fn needs_completed_stats(&self) -> bool {
        self.predicate.needs_completed_facts()
            || matches!(
                self.reduction,
                QueryReduction::Maximum(_) | QueryReduction::Sum(_)
            )
    }

    pub fn validate_stable(&self) -> Result<(), Error> {
        self.validate()?;
        if self.needs_completed_stats() {
            return Err(unsupported(
                "stable quantity cannot read completed characteristics",
            ));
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
    PriorZoneTargetStat {
        slot: u8,
        characteristic: EffectiveStat,
    },
    PaidAddonCount {
        slot: CostSlotId,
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
    pub fn requires_v4(&self) -> bool {
        matches!(self, Self::PublicQuery { quantity, .. } if quantity.requires_v4())
            || matches!(
                self,
                Self::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
            )
    }

    pub fn requires_v5(&self) -> bool {
        matches!(self, Self::PublicQuery { quantity, .. } if quantity.requires_v5())
    }

    pub fn requires_v6(&self) -> bool {
        matches!(self, Self::Captured(BoundAmountRef::PaidAddonCount { .. }))
            || matches!(self, Self::PublicQuery { quantity, .. } if quantity.requires_v6())
    }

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
    ControllerCreatedTokenThisTurn,
    ObjectMatches {
        subject: ConditionSubject,
        predicate: ObjectPredicate,
    },
    QuantityAtLeast {
        subject: ConditionSubject,
        quantity: QueryQuantity,
        minimum: i32,
    },
    SourceCounterAtLeast {
        counter: CounterKind,
        minimum: u32,
    },
    ControllerControlsOwnCommander,
}

impl PublicCondition {
    pub fn requires_v6(&self) -> bool {
        matches!(self, Self::QuantityAtLeast { quantity, .. } if quantity.requires_v6())
    }

    pub fn requires_v4(&self) -> bool {
        match self {
            Self::SourceCounterAtLeast { .. } | Self::ControllerControlsOwnCommander => true,
            Self::QuantityAtLeast { quantity, .. } => quantity.requires_v4(),
            Self::ObjectMatches { predicate, .. } => predicate.requires_v4(),
            Self::ControllerCreatedTokenThisTurn => false,
        }
    }

    pub fn requires_v5(&self) -> bool {
        match self {
            Self::ControllerCreatedTokenThisTurn => true,
            Self::QuantityAtLeast { quantity, .. } => quantity.requires_v5(),
            Self::ObjectMatches { predicate, .. } => predicate.requires_v5(),
            Self::SourceCounterAtLeast { counter, .. } => *counter == CounterKind::Page,
            Self::ControllerControlsOwnCommander => false,
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::ObjectMatches { predicate, .. } => {
                predicate.validate()?;
                if predicate.zones.as_slice() != [Zone::Battlefield]
                    || predicate.needs_completed_facts()
                {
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
            Self::SourceCounterAtLeast { minimum: 0, .. } => {
                return Err(unsupported("source counter threshold must be positive"));
            }
            Self::SourceCounterAtLeast { .. }
            | Self::ControllerControlsOwnCommander
            | Self::ControllerCreatedTokenThisTurn => {}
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
