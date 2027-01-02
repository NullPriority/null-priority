#![forbid(unsafe_code)]
//! Host adapters for `np-rules-host-effects-flow` extracted from `np-rules-native`.

#[cfg(feature = "native-game")]
pub mod callbacks;
#[cfg(feature = "native-game")]
pub(crate) mod events_shim;
#[cfg(feature = "native-game")]
pub(crate) mod layers_shim;
#[cfg(feature = "native-game")]
pub mod host_dispatch;
#[cfg(feature = "native-game")]
pub mod host_library;
#[cfg(feature = "native-game")]
pub mod host_rules;
#[cfg(feature = "native-game")]
mod shims;

#[cfg(feature = "native-game")]
pub use callbacks::EffectsFlowCallbacks;

/// Generic adapter implementing `EffectsDispatchHost`, `EffectsLibraryHost`,
/// and `EffectsRulesHost` over any [`EffectsFlowCallbacks`] implementation.
#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Default)]
pub struct EffectsFlowAdapter<C>(pub C);

#[cfg(feature = "native-game")]
pub(crate) fn invalid_state(error: impl std::fmt::Display) -> np_rules_state_data::wire::Error {
    np_rules_state_data::wire::Error::new(
        np_rules_state_data::wire::ErrorCode::InvalidState,
        error.to_string(),
    )
}

#[cfg(feature = "native-game")]
pub(crate) fn cause(
    entry: &np_rules_state_data::scheduler::StackEntry,
) -> Option<np_rules_state_data::events::EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

#[cfg(feature = "native-game")]
pub(crate) fn effect_error(
    entry: &np_rules_state_data::scheduler::StackEntry,
    error: impl Into<np_rules_state_data::wire::Error>,
) -> np_rules_state_data::wire::Error {
    error.into().with_context(np_rules_state_data::wire::ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..np_rules_state_data::wire::ErrorContext::default()
    })
}
