//! Thin shim forwarding to `np_rules_events_core::event_time_index`.

pub use np_rules_events_core::event_time_index::{
    EventTimeIndexExt, EventTimeStamp, TimeKeyExt,
};
pub use np_rules_state_data::events::event_time_index::{
    EventTimeIndex, EventTimePhase, TimeKey,
};
