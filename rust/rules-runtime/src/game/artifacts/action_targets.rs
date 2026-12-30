//! Closed card-program target and spell price data.

use serde::{Deserialize, Serialize};

use super::ObjectPredicate;
use super::cost::CostSlotId;
use super::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::state::Zone;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetRequirement {
    AnyTarget,
    PermanentOrPlayer,
    Creature,
    Player,
    OpponentPlayer,
    MentorAttackingCreature,
    Object {
        predicate: ObjectPredicate,
    },
    ObjectAlternatives {
        predicates: Vec<ObjectPredicate>,
    },
    OwnGraveyard {
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum_mana_value: Option<u32>,
    },
    StackSpell {
        exclude_self: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
}

impl TargetRequirement {
    pub fn is_opponent_only(&self) -> bool {
        matches!(self, Self::OpponentPlayer)
    }

    pub fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::PermanentOrPlayer | Self::OpponentPlayer | Self::ObjectAlternatives { .. }
        )
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct TargetGroupId(pub u16);

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetCount {
    Fixed(u16),
    Range { minimum: u16, maximum: u16 },
    PaidAddon { slot: CostSlotId, base: u16 },
}

impl TargetCount {
    /// Construct an "up to `maximum`" target cardinality using the canonical
    /// `Range { minimum: 0, maximum }` wire form (compatible with `grouped_targets.rs`).
    pub fn up_to(maximum: u16) -> Self {
        Self::Range {
            minimum: 0,
            maximum,
        }
    }

    pub fn is_up_to(self) -> bool {
        matches!(self, Self::Range { minimum: 0, maximum } if maximum > 0)
    }

    pub fn validate(self) -> Result<(), &'static str> {
        match self {
            Self::Fixed(0) => Err("a fixed target group must have an occurrence"),
            Self::Range { minimum, maximum } if minimum > maximum || maximum == 0 => {
                Err("a target group must have valid authored cardinality")
            }
            Self::PaidAddon { slot, base } if base == 0 || slot == CostSlotId::SOURCE => {
                Err("a repeatable price target group needs a valid printed base")
            }
            _ => Ok(()),
        }
    }

    fn division_maximum(self) -> Result<u16, &'static str> {
        match self {
            Self::Fixed(count) => Ok(count),
            Self::Range { minimum, maximum } if minimum > 0 => Ok(maximum),
            _ => Err("a division needs a positive bounded group"),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TargetGroup {
    pub id: TargetGroupId,
    pub requirement: TargetRequirement,
    pub count: TargetCount,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub division: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub distinct_controllers: bool,
}

impl TargetGroup {
    pub fn validate(&self) -> Result<(), &'static str> {
        self.count.validate()?;
        if let Some(total) = self.division {
            let maximum = self.count.division_maximum()?;
            if total < u32::from(maximum) || self.distinct_controllers {
                return Err("a division needs positive fixed shares and its exact target domain");
            }
        }
        if self.distinct_controllers
            && !matches!(
                &self.requirement,
                TargetRequirement::Object { predicate }
                    if predicate.zones.as_slice() == [Zone::Battlefield]
            )
        {
            return Err("distinct target controllers need a battlefield object domain");
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredTargetGroup {
    pub group: TargetGroupId,
    pub count: u16,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub controllers: Vec<crate::game::state::SeatId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageShare {
    pub group: TargetGroupId,
    pub occurrence: u16,
    pub amount: u32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostModifier {
    pub predicate: ObjectPredicate,
    pub generic_reduction: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub quantity: Option<QueryQuantity>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub applies_to_self: bool,
}

fn is_false(value: &bool) -> bool {
    !*value
}

impl CastCostModifier {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.generic_reduction == 0 {
            return Err("cast cost reductions must be positive");
        }
        if self.applies_to_self != self.quantity.is_some() {
            return Err("self cast reductions require one admitted quantity");
        }
        if let Some(quantity) = &self.quantity {
            quantity
                .validate()
                .map_err(|_| "invalid self cast reduction quantity")?;
            if quantity.domain != QueryDomain::Battlefield
                || !matches!(
                    quantity.reduction,
                    QueryReduction::Count | QueryReduction::Sum(_)
                )
            {
                return Err("self cast reductions require a stable battlefield count");
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn battlefield_creature() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn up_to_and_distinct_controllers_validate_strictly() {
        let up_to = TargetCount::up_to(2);
        assert!(up_to.is_up_to());
        assert!(up_to.validate().is_ok());
        assert!(TargetCount::up_to(0).validate().is_err());

        let distinct = TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::Object {
                predicate: battlefield_creature(),
            },
            count: up_to,
            division: None,
            distinct_controllers: true,
        };
        assert!(distinct.validate().is_ok());

        let graveyard_distinct = TargetGroup {
            requirement: TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            },
            ..distinct.clone()
        };
        assert!(graveyard_distinct.validate().is_err());

        let divided_up_to = TargetGroup {
            division: Some(2),
            distinct_controllers: false,
            ..distinct
        };
        assert!(divided_up_to.validate().is_err());

        assert!(TargetRequirement::OpponentPlayer.is_opponent_only());
        assert!(TargetRequirement::OpponentPlayer.requires_v6());
        assert!(!TargetRequirement::Player.requires_v6());
    }
}
