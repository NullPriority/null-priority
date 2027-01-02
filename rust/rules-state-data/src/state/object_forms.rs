//! Extracted pure data types from `rules-runtime/src/game/state/object_forms.rs`.

pub use np_game_state::object_forms::*;

use serde::{Deserialize, Deserializer};
use crate::layers::SoulbondPair;

pub fn deserialize_soulbond_pairs<'de, D>(
    deserializer: D,
) -> Result<Option<Vec<SoulbondPair>>, D::Error>
where
    D: Deserializer<'de>,
{
    Vec::deserialize(deserializer).map(Some)
}
