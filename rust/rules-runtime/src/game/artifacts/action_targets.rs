//! Closed card-program target and spell price data.

use serde::{Deserialize, Serialize};

use super::ObjectPredicate;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetRequirement {
    AnyTarget,
    Creature,
    Player,
    Object { predicate: ObjectPredicate },
    StackSpell { exclude_self: bool },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CastCostModifier {
    pub predicate: ObjectPredicate,
    pub generic_reduction: u16,
}

impl CastCostModifier {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.generic_reduction == 0 {
            return Err("cast cost reductions must be positive");
        }
        Ok(())
    }
}
