//! Closed static payment abilities and the committed witnesses for their use.
use serde::{Deserialize, Serialize};

use super::cost::{CostPaymentModifier, PaidObjectCost};
use super::{AbilityId, CardType, ManaColor};
use crate::game::state::{ObjectRef, Zone};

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
    pub(crate) fn modifier(self) -> CostPaymentModifier {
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

    pub(crate) fn applies(self, origin: Zone, types: &[CardType]) -> bool {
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

/// The active physical source, scoped component and actual paid object event.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticCastPaymentSource {
    pub source: ObjectRef,
    pub ability: AbilityId,
    pub grant: StaticCastPaymentGrant,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticCastPayment {
    pub authority: StaticCastPaymentSource,
    pub paid: PaidObjectCost,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color: Option<ManaColor>,
}
