//! Re-exports the shared layer host trait and helpers from `np-rules-layers-queries`
//! together with crate-local extension traits in [`prelude`].

pub use np_rules_layers_queries::host::{
    AttachmentLink, LayerHost, LiveAbilityPrograms, counter_name, damage_received_in_turn_rows,
    event_at, events_after, has_event_time, is_case, journal, scheduler_stack, scheduler_turn,
};

pub(crate) mod prelude {
    pub(crate) use np_rules_layers_queries::host::prelude::*;
    pub(crate) use crate::CharacteristicFactsExt as _;
    pub(crate) use crate::CopyValuesExt as _;
    pub(crate) use crate::SourceContinuityHistoryExt as _;
}
