//! Lossless historical state retention kept outside authoritative native play.

use std::collections::BTreeMap;

use serde::Deserialize;
use serde_json::{Map, Value, value::RawValue};

use super::{State, StateError};

#[derive(Deserialize)]
struct LegacyEnvelope<'a> {
    schema_version: u32,
    kind: &'a str,
    #[serde(borrow)]
    state: &'a RawValue,
}

/// The original Game Record v3 checkpoint. Opaque state is retained by byte
/// position, including unknown and optional members. The archive grants no
/// authority to execute, restore, or project an old checkpoint.
#[derive(Clone, Debug)]
pub struct LegacyCheckpointArchive {
    original: String,
    game_id: String,
    members: BTreeMap<String, Vec<u8>>,
}

impl LegacyCheckpointArchive {
    pub fn parse(original: String) -> Result<Self, StateError> {
        let envelope: LegacyEnvelope<'_> = serde_json::from_str(&original).map_err(|_| {
            StateError::InvalidSnapshot("malformed Game Record checkpoint envelope")
        })?;
        if envelope.schema_version != 3 || envelope.kind != "authoritative-checkpoint" {
            return Err(StateError::Unsupported("historical checkpoint envelope"));
        }
        let state: Map<String, Value> = serde_json::from_str(envelope.state.get())
            .map_err(|_| StateError::InvalidSnapshot("malformed Game Record checkpoint state"))?;
        let game_id = state
            .get("game_id")
            .and_then(Value::as_str)
            .filter(|id| !id.trim().is_empty())
            .ok_or(StateError::InvalidSnapshot("missing Game Record game id"))?
            .to_owned();
        if !state.get("players").is_some_and(Value::is_object)
            || !state.get("cards").is_some_and(Value::is_object)
        {
            return Err(StateError::InvalidSnapshot(
                "missing Game Record player or card store",
            ));
        }
        Ok(Self {
            original,
            game_id,
            members: BTreeMap::new(),
        })
    }

    pub fn game_id(&self) -> &str {
        &self.game_id
    }

    pub fn original(&self) -> &str {
        &self.original
    }

    /// Retain journals, manifests, compressed checkpoints, and supplemental
    /// private data supplied by a trusted legacy reader. Keys are archive
    /// member identifiers and are never interpreted as paths.
    pub fn with_members(mut self, members: BTreeMap<String, Vec<u8>>) -> Result<Self, StateError> {
        if members
            .keys()
            .any(|key| key.is_empty() || key == "checkpoint.json")
        {
            return Err(StateError::InvalidSnapshot(
                "invalid legacy archive member identifier",
            ));
        }
        self.members = members;
        Ok(self)
    }

    pub fn members(&self) -> &BTreeMap<String, Vec<u8>> {
        &self.members
    }

    pub fn into_native(self) -> Result<State, StateError> {
        Err(StateError::Unsupported(
            "Game Record v3 rule state is archival in this native cohort",
        ))
    }
}
