//! Lossless historical state retention kept outside authoritative native play.

pub use np_game_state::archive::LegacyCheckpointArchive;

use std::collections::BTreeMap;

use serde::Deserialize;
use serde_json::{Map, Value, value::RawValue};

use super::{State, StateError};
