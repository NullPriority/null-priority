//! Immutable native rules selection and the single stock v3 marker vocabulary.

use serde::{Deserialize, Serialize};

use super::{
    actions::ActionRuleModes, artifacts::TokenRuleModes, combat::rule_modes::CombatRuleModes,
    layers::LayersRuleModes, scheduler::SchedulerRuleModes, state::StateRuleModes,
};

/// The native snapshot contract used by this game lineage.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RulesEdition {
    #[default]
    Established,
    StateAuthority,
    VerifiedStockV3,
}

/// The immutable game rules selection. Individual mechanics own their typed modes.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RulesProfile {
    edition: RulesEdition,
    #[serde(default)]
    state_modes: StateRuleModes,
    #[serde(default)]
    combat_modes: CombatRuleModes,
    #[serde(default)]
    scheduler_modes: SchedulerRuleModes,
    #[serde(default)]
    action_modes: ActionRuleModes,
    #[serde(default)]
    layers_modes: LayersRuleModes,
    #[serde(default)]
    token_modes: TokenRuleModes,
}

/// Domain choices checked by the existing authenticated stock checkpoint reader.
/// These values have no raw snapshot decoder or standalone admission path.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct VerifiedStockRuleModes {
    pub state_modes: StateRuleModes,
    pub combat_modes: CombatRuleModes,
    pub scheduler_modes: SchedulerRuleModes,
    pub action_modes: ActionRuleModes,
    pub layers_modes: LayersRuleModes,
    pub token_modes: TokenRuleModes,
}

impl RulesProfile {
    pub(crate) fn for_verified_stock(modes: VerifiedStockRuleModes) -> Self {
        Self {
            edition: RulesEdition::VerifiedStockV3,
            state_modes: modes.state_modes,
            combat_modes: modes.combat_modes,
            scheduler_modes: modes.scheduler_modes,
            action_modes: modes.action_modes,
            layers_modes: modes.layers_modes,
            token_modes: modes.token_modes,
        }
    }

    pub fn for_catalog_schema(schema_version: u16) -> Self {
        if schema_version >= 6 {
            Self {
                edition: RulesEdition::StateAuthority,
                state_modes: StateRuleModes::current(),
                combat_modes: CombatRuleModes::current(),
                scheduler_modes: SchedulerRuleModes::current(),
                action_modes: ActionRuleModes::current(),
                layers_modes: LayersRuleModes::current(),
                token_modes: TokenRuleModes::current(),
            }
        } else {
            Self::default()
        }
    }

    pub fn edition(&self) -> RulesEdition {
        self.edition
    }

    pub fn is_established(&self) -> bool {
        *self == Self::default()
    }

    pub fn state_modes(&self) -> &StateRuleModes {
        &self.state_modes
    }

    pub fn combat_modes(&self) -> &CombatRuleModes {
        &self.combat_modes
    }

    pub fn scheduler_modes(&self) -> &SchedulerRuleModes {
        &self.scheduler_modes
    }

    pub fn action_modes(&self) -> &ActionRuleModes {
        &self.action_modes
    }

    pub fn layers_modes(&self) -> &LayersRuleModes {
        &self.layers_modes
    }

    pub fn token_modes(&self) -> &TokenRuleModes {
        &self.token_modes
    }

    pub fn native_snapshot_version(&self) -> u32 {
        match self.edition {
            RulesEdition::Established => 1,
            RulesEdition::StateAuthority | RulesEdition::VerifiedStockV3 => 2,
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
use StockCodecOutcome::{Accepted, DecodeRejected, EncodeRejected};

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
    fn rules_profile_editions_and_snapshot_versions_align() {
        let established = RulesProfile::default();
        assert!(established.is_established());
        assert_eq!(established.edition(), RulesEdition::Established);
        assert_eq!(established.native_snapshot_version(), 1);
        assert_eq!(RulesProfile::for_catalog_schema(5), established);

        let current = RulesProfile::for_catalog_schema(6);
        assert!(!current.is_established());
        assert_eq!(current.edition(), RulesEdition::StateAuthority);
        assert_eq!(current.native_snapshot_version(), 2);
        assert!(SemanticPolicy::default().is_trusted_only());
        assert!(!SemanticPolicy::ArbitrateOrPause.is_trusted_only());
    }
}
