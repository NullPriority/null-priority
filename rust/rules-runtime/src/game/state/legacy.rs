//! Thin forwarding shim for `np_rules_state::legacy`.

use super::runtime_host::RuntimeStateHost;
use super::{State, StateError};
use crate::game::{artifacts::Catalog, rules_profile::RulesProfile, state::StockImportOrigin};

pub use np_rules_state::legacy::{
    CardLegacyExt, LegacyCounterLedger, LegacyFieldAdmission, LegacyFieldPresence,
    LegacyManaSource, LegacyObjectIdentity, LegacyPriorityCandidate, LegacyPriorityCard,
    LegacyPriorityPlayer, classify_legacy_field, require_neutral_or_absent_field,
};

pub trait LegacyPriorityCandidateExt: Sized {
    fn into_native_snapshot(self, catalog: &Catalog) -> Result<super::Snapshot, StateError>;
}
impl LegacyPriorityCandidateExt for LegacyPriorityCandidate {
    fn into_native_snapshot(self, catalog: &Catalog) -> Result<super::Snapshot, StateError> {
        self.into_native_snapshot(&RuntimeStateHost, catalog).map(super::Snapshot)
    }
}
pub trait LegacyPriorityAuthorityExt: Sized {
    fn from_verified_stock_priority(
        catalog: &Catalog,
        candidate: LegacyPriorityCandidate,
        profile: RulesProfile,
        origin: StockImportOrigin,
    ) -> Result<Self, StateError>;
}

impl LegacyPriorityAuthorityExt for State {
    fn from_verified_stock_priority(
        catalog: &Catalog,
        candidate: LegacyPriorityCandidate,
        profile: RulesProfile,
        origin: StockImportOrigin,
    ) -> Result<Self, StateError> {
        <State as np_rules_state::StateLegacyExt>::from_verified_stock_priority(
            &RuntimeStateHost,
            catalog,
            candidate,
            profile,
            origin,
        )
    }
}
