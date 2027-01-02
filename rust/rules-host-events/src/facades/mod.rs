//! Host-bound facade wrappers for `np-rules-native` event shims.
//!
//! Each wrapper is parameterized by `C: EventsHostCallbacks` over
//! [`EventsAdapter<C>`](crate::EventsAdapter) so the thin shims under
//! `rust/rules-runtime/src/game/events/` only bind their host adapter constant.

pub mod destruction_regeneration;
pub mod draw_progress;
pub mod library_disclosure;
pub mod mana_production;
pub mod modifiers;
pub mod occurrences;
pub mod subscriptions;
pub mod triggers;
pub mod zone;
