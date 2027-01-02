#![forbid(unsafe_code)]
#![allow(missing_docs, clippy::all)]
//! Host adapters for `np-rules-host-scheduler` extracted from `np-rules-native`.

#[cfg(feature = "native-game")]
pub mod callbacks;
#[cfg(feature = "native-game")]
pub mod core_host;
#[cfg(feature = "native-game")]
pub mod facade;
#[cfg(feature = "native-game")]
pub mod flows_host;

#[cfg(feature = "native-game")]
pub use callbacks::SchedulerHostCallbacks;

/// Zero-overhead adapter implementing both [`np_rules_scheduler_core::host::SchedulerCoreHost`]
/// and [`np_rules_scheduler_flows::host::SchedulerFlowsHost`] over a [`SchedulerHostCallbacks`]
/// implementation supplied by `np-rules-native`.
#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Default)]
pub struct SchedulerAdapter<C>(pub C);
