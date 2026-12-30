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

/// True for counter kinds admitted only under schema-v6 (Slice 5D and keyword/shield counters).
pub(crate) fn counter_requires_v6(counter: CounterKind) -> bool {
    !matches!(
        counter,
        CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne | CounterKind::Page
    )
}

/// True when `predicate` restricts strictly to creatures (via `types_all` or exact `types_any`).
pub(crate) fn is_creature_predicate(predicate: &ObjectPredicate) -> bool {
    predicate.types_all.contains(&CardType::Creature)
        || predicate.types_any.as_slice() == [CardType::Creature]
}

fn validate_stable_battlefield_predicate(predicate: &ObjectPredicate) -> Result<(), Error> {
    predicate.validate()?;
    if predicate.zones.as_slice() != [Zone::Battlefield] || predicate.needs_completed_facts() {
        return Err(unsupported(
            "stable condition requires earlier battlefield facts",
        ));
    }
    Ok(())
}

impl QueryQuantity {
    fn is_unfiltered_zone_count(&self, zone: Zone) -> bool {
        let unfiltered = ObjectPredicate {
            zones: vec![zone],
            ..ObjectPredicate::default()
        };
        self.reduction == QueryReduction::Count && self.predicate == unfiltered
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.predicate.validate()?;
        if let QueryDomain::ControllerDevotion(color) = self.domain {
            return if color != ManaColor::Colorless
                && self.is_unfiltered_zone_count(Zone::Battlefield)
            {
                Ok(())
            } else {
                Err(unsupported(
                    "devotion requires one actual color and all controlled permanents",
                ))
            };
        }
        if self.domain == QueryDomain::ControllerHandCount {
            return if self.is_unfiltered_zone_count(Zone::Hand) {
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
        ) && !is_creature_predicate(&self.predicate)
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
        match self {
            Self::QuantityAtLeast { quantity, .. } => quantity.requires_v6(),
            Self::SourceCounterAtLeast { counter, .. } => counter_requires_v6(*counter),
            Self::ObjectMatches { .. }
            | Self::ControllerControlsOwnCommander
            | Self::ControllerCreatedTokenThisTurn => false,
        }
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
                validate_stable_battlefield_predicate(predicate)?;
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

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::instruction::CounterKeyword;

    #[test]
    fn source_counter_at_least_version_gating_covers_all_v6_counters() {
        let plus_one = PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum: 1,
        };
        assert!(plus_one.requires_v4());
        assert!(!plus_one.requires_v5());
        assert!(!plus_one.requires_v6());
        assert!(plus_one.validate().is_ok());

        let page = PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::Page,
            minimum: 2,
        };
        assert!(page.requires_v5());
        assert!(!page.requires_v6());
        assert!(page.validate().is_ok());

        for kind in [
            CounterKind::Shield,
            CounterKind::Stun,
            CounterKind::Loyalty,
            CounterKind::Lore,
            CounterKind::Charge,
            CounterKind::Fate,
            CounterKind::Oil,
            CounterKind::Time,
            CounterKind::Finality,
            CounterKind::Quest,
            CounterKind::Age,
            CounterKind::Verse,
            CounterKind::Storage,
            CounterKind::Ice,
            CounterKind::Blaze,
            CounterKind::Spore,
            CounterKind::Level,
            CounterKind::Defense,
            CounterKind::Keyword(CounterKeyword::Flying),
        ] {
            let cond = PublicCondition::SourceCounterAtLeast {
                counter: kind,
                minimum: 1,
            };
            assert!(cond.requires_v6(), "{kind:?} should require schema-v6");
            assert!(cond.validate().is_ok(), "{kind:?} should validate");
        }

        assert!(
            PublicCondition::SourceCounterAtLeast {
                counter: CounterKind::Loyalty,
                minimum: 0,
            }
            .validate()
            .is_err()
        );
    }
}
