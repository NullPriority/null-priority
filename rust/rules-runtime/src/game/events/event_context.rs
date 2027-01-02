//! Thin shim forwarding to `np_rules_events_core::event_context`.

pub use np_rules_events_core::event_context::{
    EventChanges, EventScope, event_changes, event_scope, hand_change_owner,
};
pub use np_rules_state_data::events::event_context::ZoneChangeParticipants;
