//! Closed card-program target and spell price data.

use serde::{Deserialize, Serialize};

use super::ObjectPredicate;
use super::quantity::{QueryDomain, QueryQuantity, QueryReduction};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetRequirement {
    AnyTarget,
    Creature,
    Player,
    MentorAttackingCreature,
    Object {
        predicate: ObjectPredicate,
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
