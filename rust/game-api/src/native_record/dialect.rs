//! Known v3 marker dialects. Wire presence never becomes rules authority.
//!
//! Single marker-decoding and validation owner for all 78 registered v3 version
//! markers (72 `StateMarker` + 6 `ConfigMarker`). `admission::read_marker_strict`
//! delegates directly here so missing, explicit `null`, current, authorized
//! historical, and unsupported values share one strict code path with zero
//! duplicate parsing logic.
//!
//! Note on `ConfigMarker::MulliganBottomOnKeepVersion`:
//! `_quorune_rules_native::game::rules_profile::ConfigMarker::MulliganBottomOnKeepVersion`
//! currently pins `supported_value() == None` while its `stock_wire_probe()`
//! records `accepted_small_integers == &[1]` and `native_record::opening`
//! requires `config.mulligan_bottom_on_keep_version == 1`. Until `rules_profile.rs`
//! is updated to `Some(1)`, `LegacyDialect::decode` (`ReadScope::Established`)
//! remains strictly fail-closed on that marker, while `admission::read_marker_strict`
//! validates Vanguard's codec value `1` through the explicit caller `MarkerSpec`.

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

    pub(crate) fn knows_config_marker(key: &str) -> bool {
        ConfigMarker::includes(key)
    }

    pub(crate) fn state_marker_by_name(key: &str) -> Option<StateMarker> {
        StateMarker::ALL
            .iter()
            .copied()
            .find(|marker| marker.wire_name() == key)
    }

    pub(crate) fn config_marker_by_name(key: &str) -> Option<ConfigMarker> {
        ConfigMarker::ALL
            .iter()
            .copied()
            .find(|marker| marker.wire_name() == key)
    }

    pub(crate) fn state_marker(&self, marker: StateMarker) -> MarkerPresence {
        self.state
            .get(&marker)
            .copied()
            .unwrap_or(MarkerPresence::Absent)
    }

    pub(crate) fn config_marker(&self, marker: ConfigMarker) -> MarkerPresence {
        self.config
            .get(&marker)
            .copied()
            .unwrap_or(MarkerPresence::Absent)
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

    /// Single strict marker literal parser shared across `LegacyDialect` and
    /// `native_record::admission`. Distinguishes absent, explicit `null`,
    /// malformed non-u64 literals (`InvalidData`), supported integer versions,
    /// and syntactically valid unsupported integers (`Unsupported`) without
    /// silently defaulting any value.
    pub(crate) fn decode_marker_raw(
        raw: Option<&RawValue>,
        allow_absent: bool,
        allow_null: bool,
        supported: &[u64],
        path: &str,
    ) -> io::Result<MarkerPresence> {
        let Some(raw) = raw else {
            return if allow_absent {
                Ok(MarkerPresence::Absent)
            } else {
                Err(malformed(path))
            };
        };
        if crate::native_record::admission::is_json_null(raw) {
            return if allow_null {
                Ok(MarkerPresence::Null)
            } else {
                Err(malformed(path))
            };
        }
        let value = crate::native_record::admission::parse_exact_u64(raw, path)
            .map_err(|_| malformed(path))?;
        if supported.contains(&value) {
            Ok(MarkerPresence::Version(value))
        } else {
            Err(unsupported(path))
        }
    }

    /// Decode a single marker for `native_record::admission::read_marker_strict`
    /// and route registered markers through `LegacyDialect::state_marker` /
    /// `LegacyDialect::config_marker`.
    pub(crate) fn decode_marker_for_spec(
        raw: Option<&RawValue>,
        wire_name: &str,
        path: &str,
        allow_absent: bool,
        allow_null: bool,
        supported: &[u64],
    ) -> io::Result<MarkerPresence> {
        let presence = Self::decode_marker_raw(raw, allow_absent, allow_null, supported, path)?;
        if let Some(marker) = Self::state_marker_by_name(wire_name) {
            let mut single = Self {
                state: BTreeMap::new(),
                config: BTreeMap::new(),
            };
            single.state.insert(marker, presence);
            return Ok(single.state_marker(marker));
        }
        if let Some(marker) = Self::config_marker_by_name(wire_name) {
            let mut single = Self {
                state: BTreeMap::new(),
                config: BTreeMap::new(),
            };
            single.config.insert(marker, presence);
            return Ok(single.config_marker(marker));
        }
        Ok(presence)
    }

    fn decode_in_scope(
        verified: &VerifiedCheckpoint,
        config: &BTreeMap<String, Box<RawValue>>,
        scope: ReadScope,
    ) -> io::Result<Self> {
        if let Some(key) = verified
            .state_member_names()
            .find(|key| key.ends_with("_version") && !Self::knows_state_marker(key))
        {
            return Err(unsupported(&format!("state.{key} unknown version marker")));
        }
        if let Some(key) = config
            .keys()
            .find(|key| key.ends_with("_version") && !Self::knows_config_marker(key))
        {
            return Err(unsupported(&format!("config.{key} unknown version marker")));
        }

        let state = decode_marker_table(
            StateMarker::ALL,
            "state",
            StateMarker::wire_name,
            StateMarker::supported_value,
            StateMarker::stock_wire_probe,
            |marker| match (scope, marker) {
                (ReadScope::VerifiedControlHistory, StateMarker::ControlHistoryVersion) => Some(1),
                _ => None,
            },
            |name| verified.state_member(name),
        )?;
        let config = decode_marker_table(
            ConfigMarker::ALL,
            "config",
            ConfigMarker::wire_name,
            ConfigMarker::supported_value,
            ConfigMarker::stock_wire_probe,
            |_| None,
            |name| config.get(name).map(Box::as_ref),
        )?;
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
        for (&marker, &presence) in &self.state {
            crate::native_record::admission::write_state_marker_presence(
                draft,
                marker.wire_name(),
                presence,
            )?;
        }
        Ok(())
    }

    pub(crate) fn write_config_markers(&self, config: &mut BTreeMap<String, Value>) {
        for (&marker, &presence) in &self.config {
            crate::native_record::admission::write_config_marker_presence(
                config,
                marker.wire_name(),
                presence,
            );
        }
    }
}

fn decode_marker_table<'a, M: Copy + Ord>(
    markers: &[M],
    prefix: &str,
    wire_name: impl Fn(M) -> &'static str,
    supported_value: impl Fn(M) -> Option<u64>,
    stock_probe: impl Fn(M) -> StockMarkerWireProbe,
    authorized_previous: impl Fn(M) -> Option<u64>,
    lookup: impl Fn(&'static str) -> Option<&'a RawValue>,
) -> io::Result<BTreeMap<M, MarkerPresence>> {
    markers
        .iter()
        .copied()
        .map(|marker| {
            let name = wire_name(marker);
            let probe = stock_probe(marker);
            let mut allowed = [0u64; 2];
            let mut count = 0;
            if let Some(current) = supported_value(marker) {
                allowed[count] = current;
                count += 1;
            }
            if let Some(previous) = authorized_previous(marker)
                && !allowed[..count].contains(&previous)
            {
                allowed[count] = previous;
                count += 1;
            }
            // Note: `cast_source_placement_version` records `omitted: DecodeRejected`
            // only on the held-Opt probe because that fixture set
            // `target_announcement_timing_version: 1`. When both markers are absent
            // on historical checkpoints, `MarkerPresence::Absent` is required so the
            // caller's cross-field / `ordinary_cast` gates decide eligibility.
            let presence = LegacyDialect::decode_marker_raw(
                lookup(name),
                true,
                probe.explicit_null != StockCodecOutcome::DecodeRejected,
                &allowed[..count],
                &format!("{prefix}.{name}"),
            )?;
            Ok((marker, presence))
        })
        .collect()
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

#[cfg(test)]
mod tests {
    use super::*;

    fn raw(json: &str) -> Box<RawValue> {
        RawValue::from_string(json.to_owned()).expect("valid JSON snippet")
    }

    #[test]
    fn all_78_markers_distinguish_absent_null_current_historical_and_unsupported() {
        assert_eq!(StateMarker::ALL.len(), 72);
        assert_eq!(ConfigMarker::ALL.len(), 6);
        assert_eq!(StateMarker::ALL.len() + ConfigMarker::ALL.len(), 78);

        let null_raw = raw("null");
        let zero_raw = raw("0");
        let future_raw = raw("99");
        let million_raw = raw("1000000");

        for &marker in StateMarker::ALL {
            let path = format!("state.{}", marker.wire_name());
            let probe = marker.stock_wire_probe();
            let supported = marker.supported_value();
            let allowed: Vec<u64> = supported.into_iter().collect();
            let allow_null = probe.explicit_null != StockCodecOutcome::DecodeRejected;

            assert_eq!(
                LegacyDialect::decode_marker_raw(None, true, allow_null, &allowed, &path).unwrap(),
                MarkerPresence::Absent,
                "{path} absent"
            );
            assert_eq!(
                LegacyDialect::decode_marker_raw(None, false, allow_null, &allowed, &path)
                    .unwrap_err()
                    .kind(),
                io::ErrorKind::InvalidData,
                "{path} required absent"
            );

            let null_res = LegacyDialect::decode_marker_raw(
                Some(null_raw.as_ref()),
                true,
                allow_null,
                &allowed,
                &path,
            );
            if allow_null {
                assert_eq!(null_res.unwrap(), MarkerPresence::Null, "{path} null");
            } else {
                assert_eq!(
                    null_res.unwrap_err().kind(),
                    io::ErrorKind::InvalidData,
                    "{path} null rejected"
                );
            }

            if let Some(current) = supported {
                let current_raw = raw(&current.to_string());
                assert_eq!(
                    LegacyDialect::decode_marker_raw(
                        Some(current_raw.as_ref()),
                        true,
                        allow_null,
                        &allowed,
                        &path,
                    )
                    .unwrap(),
                    MarkerPresence::Version(current),
                    "{path} current"
                );
            }
            assert_eq!(
                LegacyDialect::decode_marker_raw(
                    Some(zero_raw.as_ref()),
                    true,
                    allow_null,
                    &allowed,
                    &path,
                )
                .unwrap_err()
                .kind(),
                io::ErrorKind::Unsupported,
                "{path} zero unsupported"
            );
            assert_eq!(
                LegacyDialect::decode_marker_raw(
                    Some(future_raw.as_ref()),
                    true,
                    allow_null,
                    &allowed,
                    &path,
                )
                .unwrap_err()
                .kind(),
                io::ErrorKind::Unsupported,
                "{path} future unsupported"
            );
            assert_eq!(
                LegacyDialect::decode_marker_raw(
                    Some(million_raw.as_ref()),
                    true,
                    allow_null,
                    &allowed,
                    &path,
                )
                .unwrap_err()
                .kind(),
                io::ErrorKind::Unsupported,
                "{path} million unsupported"
            );

            for bad in ["\"1\"", "1.0", "true", "-1", "1e2"] {
                let bad_raw = raw(bad);
                assert_eq!(
                    LegacyDialect::decode_marker_raw(
                        Some(bad_raw.as_ref()),
                        true,
                        allow_null,
                        &allowed,
                        &path,
                    )
                    .unwrap_err()
                    .kind(),
                    io::ErrorKind::InvalidData,
                    "{path} bad literal {bad}"
                );
            }

            assert_eq!(
                LegacyDialect::state_marker_by_name(marker.wire_name()),
                Some(marker)
            );
        }

        for &marker in ConfigMarker::ALL {
            let path = format!("config.{}", marker.wire_name());
            let probe = marker.stock_wire_probe();
            let supported = marker.supported_value();
            let allowed: Vec<u64> = supported.into_iter().collect();
            let allow_null = probe.explicit_null != StockCodecOutcome::DecodeRejected;
            assert_eq!(
                LegacyDialect::decode_marker_raw(
                    Some(null_raw.as_ref()),
                    true,
                    allow_null,
                    &allowed,
                    &path,
                )
                .unwrap_err()
                .kind(),
                io::ErrorKind::InvalidData,
                "{path} config null rejected"
            );
            let Some(current) = supported else {
                panic!("{path} must declare its pinned supported_value in rules_profile.rs");
            };
            let current_raw = raw(&current.to_string());
            assert_eq!(
                LegacyDialect::decode_marker_raw(
                    Some(current_raw.as_ref()),
                    true,
                    allow_null,
                    &allowed,
                    &path,
                )
                .unwrap(),
                MarkerPresence::Version(current),
                "{path} current"
            );
            assert_eq!(
                LegacyDialect::config_marker_by_name(marker.wire_name()),
                Some(marker)
            );
        }
    }
}
