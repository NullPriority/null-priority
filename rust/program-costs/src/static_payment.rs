//! Authored static payment grants and their immutable applicability rules.
use serde::{Deserialize, Serialize};

use super::CardType;
use super::cost::CostPaymentModifier;
use np_game_types::object::Zone;

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticCastPaymentGrant {
    ConvokeArtifact,
    ConvokeCreature,
    ConvokeNoncreature,
    ConvokeFromExile,
    ConvokeNoncreatureFromExile,
    ImproviseNonartifact,
    ImproviseNoncreature,
    Delve,
}

impl StaticCastPaymentGrant {
    pub fn modifier(self) -> CostPaymentModifier {
        use CostPaymentModifier::{Convoke, Delve, Improvise};
        match self {
            Self::ConvokeArtifact
            | Self::ConvokeCreature
            | Self::ConvokeNoncreature
            | Self::ConvokeFromExile
            | Self::ConvokeNoncreatureFromExile => Convoke,
            Self::ImproviseNonartifact | Self::ImproviseNoncreature => Improvise,
            Self::Delve => Delve,
        }
    }

    pub fn applies(self, origin: Zone, types: &[CardType]) -> bool {
        let creature = types.contains(&CardType::Creature);
        let artifact = types.contains(&CardType::Artifact);
        match self {
            Self::ConvokeArtifact => artifact,
            Self::ConvokeCreature => creature,
            Self::ConvokeNoncreature | Self::ImproviseNoncreature => !creature,
            Self::ConvokeFromExile => origin == Zone::Exile,
            Self::ConvokeNoncreatureFromExile => origin == Zone::Exile && !creature,
            Self::ImproviseNonartifact => !artifact,
            Self::Delve => true,
        }
    }
}
