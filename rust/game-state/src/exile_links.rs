//! Exact committed exile membership for linked effect instances.

use np_game_types::identity::{EventId, ObjectRef};
use serde::{Deserialize, Serialize};

pub use np_game_types::object::{ChampionPairKey, ExileLinkLifetime};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExileLink {
    pub source: ObjectRef,
    pub subject: ObjectRef,
    pub arrival_event: EventId,
    pub lifetime: ExileLinkLifetime,
}
