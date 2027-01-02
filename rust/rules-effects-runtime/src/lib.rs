#![forbid(unsafe_code)]
//! Extracted runtime effects orchestration crate `np-rules-effects-runtime`.
//!
//! Owns the production effects orchestration, forwarding shims, and
//! [`EffectsRuntimeFlowCallbacks`] adapter, parameterized over the compact
//! [`EffectsRuntimeCallbacks`] upward callback trait.

#[cfg(feature = "native-game")]
pub mod callbacks;
#[cfg(feature = "native-game")]
pub mod effects;
#[cfg(feature = "native-game")]
pub(crate) mod events_shim;
#[cfg(feature = "native-game")]
pub mod host_dispatch;
#[cfg(feature = "native-game")]
pub(crate) mod layers_shim;
#[cfg(feature = "native-game")]
pub mod shims;
#[cfg(feature = "native-game")]
pub mod types;

#[cfg(feature = "native-game")]
pub use callbacks::EffectsRuntimeCallbacks;
#[cfg(feature = "native-game")]
pub use host_dispatch::EffectsRuntimeFlowCallbacks;
#[cfg(feature = "native-game")]
pub use types::{
    ChooseDamageSourceRequestExt, EffectDecision, EffectProgress, InstructionFrameExt,
    InstructionOutcome, PendingInstructionExt,
};

#[cfg(feature = "native-game")]
pub(crate) fn board_adapter<C: EffectsRuntimeCallbacks>(
    cb: &C,
) -> np_rules_host_effects_board::EffectsBoardAdapter<C::BoardCallbacks> {
    np_rules_host_effects_board::EffectsBoardAdapter(cb.board_callbacks())
}

#[cfg(feature = "native-game")]
pub(crate) fn flow_adapter<C: EffectsRuntimeCallbacks>(
    cb: &C,
) -> np_rules_host_effects_flow::EffectsFlowAdapter<EffectsRuntimeFlowCallbacks<C>> {
    np_rules_host_effects_flow::EffectsFlowAdapter(EffectsRuntimeFlowCallbacks(*cb))
}
