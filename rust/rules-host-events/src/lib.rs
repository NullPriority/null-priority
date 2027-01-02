#![forbid(unsafe_code)]
//! Host adapters for `np-rules-host-events` extracted from `np-rules-native`.

#[cfg(feature = "native-game")]
pub mod callbacks;
#[cfg(feature = "native-game")]
pub mod facades;
#[cfg(feature = "native-game")]
pub mod host_core;
#[cfg(feature = "native-game")]
pub mod host_domains;
#[cfg(feature = "native-game")]
pub mod host_occurrences;
#[cfg(feature = "native-game")]
pub mod host_zones;

#[cfg(feature = "native-game")]
pub use callbacks::EventsHostCallbacks;

/// Generic host adapter implementing [`np_rules_events_core::host::EventsCoreHost`],
/// [`np_rules_events_occurrences::host::EventOccurrencesHost`],
/// [`np_rules_events_zones::host::EventsZonesHost`], and
/// [`np_rules_events_domains::host::EventsDomainsHost`] over any `C: EventsHostCallbacks`.
#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Default)]
pub struct EventsAdapter<C>(pub C);

#[cfg(feature = "native-game")]
impl<C> EventsAdapter<C> {
    #[inline]
    pub const fn new(inner: C) -> Self {
        Self(inner)
    }
}
