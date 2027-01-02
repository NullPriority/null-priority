#![forbid(unsafe_code)]
//! Host adapters for `np-rules-host-effects-board` extracted from `np-rules-native`.

#[cfg(feature = "native-game")]
pub(crate) mod bridge;
#[cfg(feature = "native-game")]
pub mod callbacks;
#[cfg(feature = "native-game")]
mod combat_shims;
#[cfg(feature = "native-game")]
pub(crate) mod ext;
#[cfg(feature = "native-game")]
pub mod host_core;
#[cfg(feature = "native-game")]
pub mod host_permanents;
#[cfg(feature = "native-game")]
pub mod host_private;
#[cfg(feature = "native-game")]
pub mod host_zones;
#[cfg(feature = "native-game")]
mod layer_shims;
#[cfg(feature = "native-game")]
mod shims;
#[cfg(feature = "native-game")]
mod state_shims;
#[cfg(feature = "native-game")]
pub mod types;

/// Generic zero-overhead host adapter implementing `EffectsCoreHost`,
/// `EffectsZonesHost`, `EffectsPermanentsHost`, and `EffectsPrivateHost`
/// on top of an [`EffectsBoardCallbacks`](callbacks::EffectsBoardCallbacks) provider.
#[cfg(feature = "native-game")]
#[derive(Copy, Clone, Debug, Default)]
pub struct EffectsBoardAdapter<C>(pub C);

#[cfg(feature = "native-game")]
pub use callbacks::EffectsBoardCallbacks;
