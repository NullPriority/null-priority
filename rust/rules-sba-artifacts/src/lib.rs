#![forbid(unsafe_code)]
//! Extracted state-based actions (`sba`) and runtime artifact helpers (`artifacts`).
//!
//! Pure data/validation helpers need no host callbacks. Upward calls into
//! scheduler, layers, attachments, events, and effect modules are routed
//! through [`callbacks::SbaCallbacks`] and [`artifacts::target_prohibition::TargetProhibitionCallbacks`].

#[cfg(feature = "native-game")]
pub mod artifacts;
#[cfg(feature = "native-game")]
pub mod callbacks;
#[cfg(feature = "native-game")]
pub mod sba;
