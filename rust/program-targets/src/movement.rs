//! Closed destinations for announced public target movement.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnnouncedTargetMove {
    BattlefieldToOwnerHand,
    BattlefieldToExile,
    GraveyardToExile,
    OwnGraveyardToBattlefield,
}
