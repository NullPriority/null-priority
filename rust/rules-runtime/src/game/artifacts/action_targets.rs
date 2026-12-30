//! Closed card-program target and spell price data.

use serde::{Deserialize, Serialize};

use super::ObjectPredicate;
use super::cost::CostSlotId;
use super::quantity::{QueryDomain, QueryQuantity, QueryReduction};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetRequirement {
    AnyTarget,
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
        match self.count {
            TargetCount::Fixed(0) => return Err("a fixed target group must have an occurrence"),
            TargetCount::Range { minimum, maximum } if minimum > maximum || maximum == 0 => {
                return Err("a target group must have valid authored cardinality");
            }
            TargetCount::PaidAddon { slot, base } if base == 0 || slot == CostSlotId::SOURCE => {
                return Err("a repeatable price target group needs a valid printed base");
            }
            _ => {}
        }
        if let Some(total) = self.division {
            let maximum = match self.count {
                TargetCount::Fixed(count) => count,
                TargetCount::Range { minimum, maximum } if minimum > 0 => maximum,
                _ => return Err("a division needs a positive bounded group"),
            };
            if total < u32::from(maximum) || self.distinct_controllers {
                return Err("a division needs positive fixed shares and its exact target domain");
            }
        }
        if self.distinct_controllers
            && !matches!(self.requirement, TargetRequirement::Object { .. })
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
