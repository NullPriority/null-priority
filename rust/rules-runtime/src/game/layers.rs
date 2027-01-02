//! Thin forwarding shim wiring `np-rules-layers` into `np-rules-native`.

pub mod conditional_groups;
pub(crate) mod facts;
pub(crate) mod predicates;
pub(crate) mod runtime_host;
#[cfg(test)]
mod tests;

pub use facts::CharacteristicRead;
pub use predicates::{
    ExtendedObjectFilters, MatchContext, matches, matches_any, matches_live_combat_state,
    matches_source_facts, matches_with_state, select_battlefield, select_battlefield_any,
    select_battlefield_extended,
};

use runtime_host::RuntimeLayerHost;

// Pure types, traits, constants, and host-free functions re-exported directly:

np_rules_host_effects_board::define_layer_shims!();
