//! Known v3 marker dialects. Wire presence never becomes rules authority.

use std::collections::BTreeMap;
use std::io;

use serde_json::{Value, value::RawValue};

use crate::{CheckpointDraft, VerifiedCheckpoint};

pub(crate) use _quorune_rules_native::game::rules_profile::{
    ConfigMarker, MarkerPresence, StateMarker,
};
use _quorune_rules_native::game::rules_profile::{StockCodecOutcome, StockMarkerWireProbe};

/// Each legacy marker is parsed and preserved exactly once. Keep this with
/// the verified record projection data, outside the live Game.
pub(crate) struct LegacyDialect {
    state: BTreeMap<StateMarker, MarkerPresence>,
    config: BTreeMap<ConfigMarker, MarkerPresence>,
}

/// Proof of only the versions presently implemented by the first ordinary
/// cast writer. This is not a player capability or a price/grant.
pub(crate) struct OrdinaryCastDialect(());

#[derive(Clone, Copy)]
enum ReadScope {
    Established,
    VerifiedControlHistory,
}

impl LegacyDialect {
    pub(crate) fn knows_state_marker(key: &str) -> bool {
        StateMarker::includes(key)
    }

    pub(crate) fn state_marker(&self, marker: StateMarker) -> MarkerPresence {
        self.state.get(&marker).copied().unwrap_or(MarkerPresence::Absent)
    }

    pub(crate) fn config_marker(&self, marker: ConfigMarker) -> MarkerPresence {
        self.config.get(&marker).copied().unwrap_or(MarkerPresence::Absent)
    }

    pub(crate) fn decode(
        verified: &VerifiedCheckpoint,
        config: &BTreeMap<String, Box<RawValue>>,
    ) -> io::Result<Self> {
        Self::decode_in_scope(verified, config, ReadScope::Established)
    }

    pub(crate) fn decode_for_verified_control_history(
        verified: &VerifiedCheckpoint,
        config: &BTreeMap<String, Box<RawValue>>,
    ) -> io::Result<Self> {
        Self::decode_in_scope(verified, config, ReadScope::VerifiedControlHistory)
    }

    fn decode_in_scope(
        verified: &VerifiedCheckpoint,
        config: &BTreeMap<String, Box<RawValue>>,
        scope: ReadScope,
    ) -> io::Result<Self> {
        if let Some(key) = verified
            .state_member_names()
            .find(|key| key.ends_with("_version") && !StateMarker::includes(key))
        {
            return Err(unsupported(&format!("state.{key} unknown version marker")));
        }
        if let Some(key) = config
            .keys()
            .find(|key| key.ends_with("_version") && !ConfigMarker::includes(key))
        {
            return Err(unsupported(&format!("config.{key} unknown version marker")));
        }

        let state = StateMarker::ALL
            .iter()
            .copied()
            .map(|marker| {
                let authorized_previous = match (scope, marker) {
                    (ReadScope::VerifiedControlHistory, StateMarker::ControlHistoryVersion) => Some(1),
                    _ => None,
                };
                let presence = read_marker(
                    verified.state_member(marker.wire_name()),
                    marker.supported_value(),
                    authorized_previous,
                    marker.stock_wire_probe(),
                    &format!("state.{}", marker.wire_name()),
                )?;
                Ok((marker, presence))
            })
            .collect::<io::Result<_>>()?;
        let config = ConfigMarker::ALL
            .iter()
            .copied()
            .map(|marker| {
                let presence = read_marker(
                    config.get(marker.wire_name()).map(Box::as_ref),
                    marker.supported_value(),
                    None,
                    marker.stock_wire_probe(),
                    &format!("config.{}", marker.wire_name()),
                )?;
                Ok((marker, presence))
            })
            .collect::<io::Result<_>>()?;
        Ok(Self { state, config })
    }

    /// Only certify the exact ordinary paid stack/cast receipt dialect.
    /// Missing or old timing flags remain eligible for the older neutral
    /// pass codec when it has its own complete witness.
    pub(crate) fn ordinary_cast(&self) -> io::Result<OrdinaryCastDialect> {
        for marker in [
            StateMarker::StateVersion,
            StateMarker::SpellManaCountsVersion,
            StateMarker::CastSourcePlacementVersion,
            StateMarker::TargetAnnouncementTimingVersion,
            StateMarker::CastEventTypeSnapshotVersion,
            StateMarker::CardPlayEventFactVersion,
            StateMarker::StackResolutionAuthorityVersion,
            StateMarker::PrintedManaCostVersion,
            StateMarker::ManaCostOrderVersion,
            StateMarker::RegisteredIdentityVersion,
            StateMarker::PermanentEntryIdentityVersion,
        ] {
            let expected = marker
                .supported_value()
                .ok_or_else(|| unsupported(marker.wire_name()))?;
            if self.state_marker(marker) != MarkerPresence::Version(expected) {
                return Err(unsupported(&format!(
                    "state.{} ordinary cast dialect",
                    marker.wire_name()
                )));
            }
        }
        Ok(OrdinaryCastDialect(()))
    }

    pub(crate) fn write_state_markers(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        for (marker, presence) in &self.state {
            match presence {
                MarkerPresence::Absent => draft.remove(marker.wire_name())?,
                MarkerPresence::Null => draft.set(marker.wire_name(), &Value::Null)?,
                MarkerPresence::Version(value) => draft.set(marker.wire_name(), value)?,
            }
        }
        Ok(())
    }

    pub(crate) fn write_config_markers(&self, config: &mut BTreeMap<String, Value>) {
        for (marker, presence) in &self.config {
            let key = marker.wire_name();
            match presence {
                MarkerPresence::Absent => {
                    config.remove(key);
                }
                MarkerPresence::Null => {
                    config.insert(key.to_owned(), Value::Null);
                }
                MarkerPresence::Version(version) => {
                    config.insert(key.to_owned(), Value::from(*version));
                }
            }
        }
    }
}

fn read_marker(
    raw: Option<&RawValue>,
    supported: Option<u64>,
    authorized_previous: Option<u64>,
    stock_probe: StockMarkerWireProbe,
    path: &str,
) -> io::Result<MarkerPresence> {
    let Some(raw) = raw else {
        return Ok(MarkerPresence::Absent);
    };
    match serde_json::from_str::<Option<u64>>(raw.get()) {
        Ok(None) if stock_probe.explicit_null == StockCodecOutcome::DecodeRejected => {
            Err(malformed(path))
        }
        Ok(None) => Ok(MarkerPresence::Null),
        Ok(Some(value)) if Some(value) == supported || Some(value) == authorized_previous => {
            Ok(MarkerPresence::Version(value))
        }
        Ok(Some(_)) => Err(unsupported(path)),
        Err(_) => Err(malformed(path)),
    }
}

fn malformed(path: &str) -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        format!("malformed v3 dialect {path}"),
    )
}

fn unsupported(path: &str) -> io::Error {
    io::Error::new(
        io::ErrorKind::Unsupported,
        format!("unsupported v3 dialect {path}"),
    )
}
