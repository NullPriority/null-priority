//! Static blocker and attack-tax descriptors.

use serde::{Deserialize, Serialize};
use crate::artifacts::{CardType, ObjectPredicate, PowerBound};
use np_game_types::object::Zone;
use np_game_types::error::{Error, ErrorCode};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockerRestriction {
    pub predicate: ObjectPredicate,
}

impl BlockerRestriction {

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

/// Which attack recipients a defending player's attack-tax effect protects (CR 508.1h).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackTaxScope {
    /// Ghostly Prison / Propaganda / Windborn Muse: taxes only attacks on the player.
    PlayerOnly,
    /// Onakke Oathkeeper: taxes only attacks on planeswalkers controlled by the defending player.
    PlaneswalkerOnly,
    /// Sphere of Safety: taxes attacks on the player or planeswalkers they control.
    PlayerOrPlaneswalker,
    /// Generalized tax also covering battles protected by the defending player.
    PlayerOrPlaneswalkerOrBattle,
}
