//! Shared native rules edition, semantic policy, and the single stock v3 marker vocabulary.

use serde::{Deserialize, Serialize};

/// The native snapshot contract used by this game lineage.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RulesEdition {
    #[default]
    Established,
    StateAuthority,
    VerifiedStockV3,
}

impl RulesEdition {
    pub fn native_snapshot_version(&self) -> u32 {
        match self {
            Self::Established => 1,
            Self::StateAuthority | Self::VerifiedStockV3 => 2,
        }
    }
}

/// Selects the native engine's treatment of registered semantic resolution.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SemanticPolicy {
    ArbitrateOrPause,
    #[default]
    TrustedOnly,
}

impl SemanticPolicy {
    pub fn is_trusted_only(&self) -> bool {
        *self == Self::TrustedOnly
    }
}

pub use np_game_types::markers::{
    ConfigMarker, MarkerPresence, StateMarker, StockCodecOutcome, StockMarkerWireProbe,
};

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn all_78_markers_have_unique_wire_names_supported_values_and_matching_stock_probes() {
        assert_eq!(StateMarker::ALL.len(), 72);
        assert_eq!(ConfigMarker::ALL.len(), 6);
        assert_eq!(StateMarker::ALL.len() + ConfigMarker::ALL.len(), 78);

        let mut names = BTreeSet::new();
        for marker in StateMarker::ALL {
            let name = marker.wire_name();
            assert!(!name.is_empty() && name.ends_with("_version"));
            assert!(name.bytes().all(|b| b.is_ascii_lowercase() || b == b'_'));
            assert!(names.insert(name), "duplicate marker wire name: {name}");
            let supported = marker
                .supported_value()
                .expect("every state marker has an explicit supported value");
            assert!(supported >= 1);
            let probe = marker.stock_wire_probe();
            assert!(
                probe.accepted_small_integers.contains(&supported),
                "state marker {name} supported value {supported} missing from probe {:?}",
                probe.accepted_small_integers
            );
            assert!(StateMarker::includes(name));
            assert!(!ConfigMarker::includes(name));
        }
        for marker in ConfigMarker::ALL {
            let name = marker.wire_name();
            assert!(!name.is_empty() && name.ends_with("_version"));
            assert!(name.bytes().all(|b| b.is_ascii_lowercase() || b == b'_'));
            assert!(names.insert(name), "duplicate marker wire name: {name}");
            let supported = marker
                .supported_value()
                .expect("every config marker has an explicit supported value");
            assert!(supported >= 1);
            let probe = marker.stock_wire_probe();
            assert!(
                probe.accepted_small_integers.contains(&supported),
                "config marker {name} supported value {supported} missing from probe {:?}",
                probe.accepted_small_integers
            );
            assert!(ConfigMarker::includes(name));
            assert!(!StateMarker::includes(name));
        }
        assert_eq!(names.len(), 78);
        assert!(!StateMarker::includes("nonexistent_version"));
        assert!(!ConfigMarker::includes("nonexistent_version"));
    }

    #[test]
    fn rules_edition_and_semantic_policy_defaults_align() {
        assert_eq!(RulesEdition::default(), RulesEdition::Established);
        assert_eq!(RulesEdition::Established.native_snapshot_version(), 1);
        assert_eq!(RulesEdition::StateAuthority.native_snapshot_version(), 2);
        assert_eq!(RulesEdition::VerifiedStockV3.native_snapshot_version(), 2);
        assert!(SemanticPolicy::default().is_trusted_only());
        assert!(!SemanticPolicy::ArbitrateOrPause.is_trusted_only());
    }
}
