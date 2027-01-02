#![forbid(unsafe_code)]
//! Extracted host adapters and priority action orchestration for `np-rules-host-actions`.

#[cfg(feature = "native-game")]
pub mod actions;
#[cfg(feature = "native-game")]
pub mod callbacks;
#[cfg(feature = "native-game")]
pub mod facade;
#[cfg(feature = "native-game")]
pub mod hosts;

#[cfg(feature = "native-game")]
pub use callbacks::ActionsHostCallbacks;

/// Zero-overhead adapter implementing
/// [`np_rules_actions_targets::host::ActionsTargetsHost`],
/// [`np_rules_actions_payment::host::ActionsPaymentHost`], and
/// [`np_rules_actions_casting::host::ActionsCastingHost`] over any
/// `C: ActionsHostCallbacks`.
#[cfg(feature = "native-game")]
#[derive(Clone, Copy, Debug, Default)]
pub struct ActionsAdapter<C>(pub C);

#[cfg(feature = "native-game")]
impl<C> ActionsAdapter<C> {
    #[inline]
    pub const fn new(inner: C) -> Self {
        Self(inner)
    }
}
