//! Lossless historical state retention kept outside authoritative native play.

pub use np_game_state::archive::LegacyCheckpointArchive;

use std::collections::BTreeMap;

use serde::Deserialize;
use serde_json::{Map, Value, value::RawValue};

use super::{State, StateError};

pub trait LegacyCheckpointArchiveExt: Sized {
    fn into_native(self) -> Result<State, StateError>;
}

impl LegacyCheckpointArchiveExt for LegacyCheckpointArchive {
    fn into_native(self) -> Result<State, StateError> {
        Err(StateError::Unsupported(
            "Game Record v3 rule state is archival in this native cohort",
        ))
    }
}


