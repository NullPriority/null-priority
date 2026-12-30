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
//! pins `supported_value() == Some(1)`, matching `stock_wire_probe()`
//! (`accepted_small_integers == &[1]`) and `native_record::opening`'s requirement
//! that `config.mulligan_bottom_on_keep_version == 1`. All 78 registered markers
//! (72 `StateMarker` + 6 `ConfigMarker`) now share one strict decode contract.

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

    pub(crate) fn state_marker_version_or_zero(&self, marker: StateMarker) -> u64 {
        match self.state_marker(marker) {
            MarkerPresence::Absent | MarkerPresence::Null => 0,
            MarkerPresence::Version(value) => value,
        }
    }

    pub(crate) fn require_state_version(&self, marker: StateMarker, expected: u64) -> io::Result<()> {
        if self.state_marker(marker) == MarkerPresence::Version(expected) {
            Ok(())
        } else {
            Err(unsupported(&format!("state.{}", marker.wire_name())))
        }
    }

    pub(crate) fn require_config_version(&self, marker: ConfigMarker, expected: u64) -> io::Result<()> {
        if self.config_marker(marker) == MarkerPresence::Version(expected) {
            Ok(())
        } else {
            Err(unsupported(&format!("config.{}", marker.wire_name())))
        }
    }

    /// Verify `manifest.format` parity for a set of registered state markers.
    /// Absent and explicit `null` checkpoint markers normalize to `0`, while
    /// `manifest.format.<key>: null` is rejected unless the marker appears in
    /// `manifest_null_as_zero`.
    pub(crate) fn verify_manifest_format_markers(
        &self,
        manifest_format: &serde_json::Map<String, Value>,
        markers: &[StateMarker],
        manifest_null_as_zero: &[StateMarker],
    ) -> io::Result<()> {
        for &marker in markers {
            let key = marker.wire_name();
            let represented = self.state_marker_version_or_zero(marker);
            let declared = match manifest_format.get(key) {
                None => 0,
                Some(Value::Null) if manifest_null_as_zero.contains(&marker) => 0,
                Some(value) => value
                    .as_u64()
                    .ok_or_else(|| malformed(&format!("manifest.format.{key}")))?,
            };
            if represented != declared {
                return Err(malformed(&format!(
                    "manifest.format.{key} differs from the checkpoint",
                )));
            }
        }
        Ok(())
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

    #[test]
    fn mulligan_bottom_on_keep_and_manifest_parity_stay_aligned() {
        assert_eq!(
            ConfigMarker::MulliganBottomOnKeepVersion.supported_value(),
            Some(1)
        );
        let mut dialect = LegacyDialect {
            state: BTreeMap::new(),
            config: BTreeMap::new(),
        };
        dialect
            .state
            .insert(StateMarker::ControlHistoryVersion, MarkerPresence::Version(2));
        dialect
            .state
            .insert(StateMarker::RegisteredIdentityVersion, MarkerPresence::Absent);
        dialect.config.insert(
            ConfigMarker::MulliganBottomOnKeepVersion,
            MarkerPresence::Version(1),
        );
        assert!(dialect.require_state_version(StateMarker::ControlHistoryVersion, 2).is_ok());
        assert_eq!(
            dialect
                .require_state_version(StateMarker::ControlHistoryVersion, 1)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
        assert!(
            dialect
                .require_config_version(ConfigMarker::MulliganBottomOnKeepVersion, 1)
                .is_ok()
        );
        let ok_format = serde_json::json!({
            "control_history_version": 2,
            "registered_identity_version": null,
        });
        assert!(
            dialect
                .verify_manifest_format_markers(
                    ok_format.as_object().unwrap(),
                    &[
                        StateMarker::ControlHistoryVersion,
                        StateMarker::RegisteredIdentityVersion,
                    ],
                    &[StateMarker::RegisteredIdentityVersion],
                )
                .is_ok()
        );
        // Without explicit null allowance, `null` in manifest.format is malformed.
        assert_eq!(
            dialect
                .verify_manifest_format_markers(
                    ok_format.as_object().unwrap(),
                    &[StateMarker::RegisteredIdentityVersion],
                    &[],
                )
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        // Mismatched integer between checkpoint and manifest.format is malformed.
        let bad_format = serde_json::json!({"control_history_version": 1});
        assert_eq!(
            dialect
                .verify_manifest_format_markers(
                    bad_format.as_object().unwrap(),
                    &[StateMarker::ControlHistoryVersion],
                    &[],
                )
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        // Ordinary cast dialect fails closed when required markers are missing.
        assert_eq!(
            dialect.ordinary_cast().err().map(|err| err.kind()),
            Some(io::ErrorKind::Unsupported)
        );
    }

    #[test]
    fn decode_rejects_unknown_version_markers() {
        let verified = crate::native_record::admission::test_verified_from_json(
            r#"{"game_id":"g-unk","revision":1,"events":[],"capabilities":{},"future_unknown_version":1}"#,
        );
        let empty_cfg = BTreeMap::new();
        assert_eq!(
            LegacyDialect::decode(&verified, &empty_cfg)
                .err()
                .map(|err| err.kind()),
            Some(io::ErrorKind::Unsupported)
        );

        let clean = crate::native_record::admission::test_verified_from_json(
            r#"{"game_id":"g-clean","revision":1,"events":[],"capabilities":{}}"#,
        );
        let mut bad_cfg = BTreeMap::new();
        bad_cfg.insert("mystery_rule_version".to_owned(), raw("1"));
        assert_eq!(
            LegacyDialect::decode(&clean, &bad_cfg)
                .err()
                .map(|err| err.kind()),
            Some(io::ErrorKind::Unsupported)
        );
    }
}
