//! Source-bound restrictions evaluated on the actual blocker at declaration.

use crate::game::artifacts::{CardType, ObjectPredicate, PowerBound};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockerRestriction {
    pub predicate: ObjectPredicate,
}

impl BlockerRestriction {
    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version != 4
            || !matches!(self.predicate.power, Some(PowerBound::AtMost(_)))
            || self.predicate
                != (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: self.predicate.power,
                    ..ObjectPredicate::default()
                })
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Blocker restriction requires a V4 source-bound creature power upper bound",
            ));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_battlefield_creature_power_upper_bounds_are_admitted() {
        let mut restriction = BlockerRestriction {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(2)),
                ..ObjectPredicate::default()
            },
        };
        assert!(restriction.validate(4).is_ok());
        assert!(restriction.validate(3).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        assert!(restriction.validate(4).is_ok());
        restriction.predicate.power = Some(PowerBound::AtLeast(3));
        assert!(restriction.validate(4).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        restriction.predicate.subtypes_any.push("bear".into());
        assert!(restriction.validate(4).is_err());
    }
}
