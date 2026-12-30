//! Source-bound restrictions evaluated on the actual blocker at declaration.

use crate::game::artifacts::{CardType, ObjectPredicate, PowerBound};
use crate::game::layers::{CharacteristicFacts, MatchContext, matches};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockerRestriction {
    pub predicate: ObjectPredicate,
}

impl BlockerRestriction {
    /// Returns whether this source-bound restriction forbids `blocker` from
    /// blocking `attacker`, reusing the shared layer predicate matcher.
    pub fn forbids_blocker(
        &self,
        attacker: &CharacteristicFacts,
        blocker: &CharacteristicFacts,
    ) -> bool {
        matches(
            blocker,
            &self.predicate,
            MatchContext {
                controller: attacker.controller,
                source: Some(attacker.reference),
            },
        )
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if !matches!(schema_version, 4 | 5 | 6)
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
                "Blocker restriction requires a versioned source-bound creature power upper bound",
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
        assert!(restriction.validate(5).is_ok());
        assert!(restriction.validate(3).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        assert!(restriction.validate(4).is_ok());
        restriction.predicate.power = Some(PowerBound::AtLeast(3));
        assert!(restriction.validate(4).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        restriction.predicate.subtypes_any.push("bear".into());
        assert!(restriction.validate(4).is_err());
    }

    #[test]
    fn forbids_blocker_evaluates_power_upper_bound_with_attacker_context() {
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let facts = |id: u64, power: i32| CharacteristicFacts {
            reference: ObjectRef {
                id: ObjectId(id),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(if id == 1 { 0 } else { 1 }),
            name: format!("Creature {id}"),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            legendary: false,
            snow: false,
            colors: Vec::new(),
            mana_value: None,
            power: Some(power),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        };
        let restriction = BlockerRestriction {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(2)),
                ..ObjectPredicate::default()
            },
        };
        let attacker = facts(1, 3);
        assert!(restriction.forbids_blocker(&attacker, &facts(2, 2)));
        assert!(!restriction.forbids_blocker(&attacker, &facts(3, 3)));
    }
}
