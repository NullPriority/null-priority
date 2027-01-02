//! Immutable native rules selection and the single stock v3 marker vocabulary.

pub use np_rules_state_data::rules_profile::{RulesProfile, VerifiedStockRuleModes};

use serde::{Deserialize, Serialize};

use super::{
    actions::ActionRuleModes, artifacts::TokenRuleModes, combat::rule_modes::CombatRuleModes,
    layers::LayersRuleModes, scheduler::SchedulerRuleModes, state::StateRuleModes,
};

pub use np_game_catalog::rules_profile::{
    ConfigMarker, MarkerPresence, RulesEdition, SemanticPolicy, StateMarker,
    StockCodecOutcome, StockMarkerWireProbe,
};


#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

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
