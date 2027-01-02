#![forbid(unsafe_code)]
//! Standalone projection, pack-emission, and gap-ranking crate built above `np-lowering`.

#[cfg(feature = "native-game")]
pub mod project;
#[cfg(feature = "native-game")]
pub mod rank;
