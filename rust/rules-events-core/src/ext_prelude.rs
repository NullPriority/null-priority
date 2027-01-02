//! Internal prelude re-exporting local extension traits for `np-rules-events-core`.

#![allow(unused_imports)]
pub(crate) use crate::compat::{
    CardAccessExt as _, CardDefAccessExt as _, CharacteristicFactsAccessExt as _,
    DelayedTriggerAccessExt as _, DepartureHistoryAccessExt as _, DepartureReceiptAccessExt as _,
    SourceColorsAccessExt as _, StateAccessExt as _, TriggerContextAccessExt as _,
    ZoneDepartureAccessExt as _,
};
pub(crate) use crate::event_time_index::{EventTimeIndexExt as _, TimeKeyExt as _};
pub(crate) use crate::modifiers::{CatalogModifierExt as _, ScopedPreventionRuleExt as _};
pub(crate) use crate::replacement_order::EventPathExt as _;
pub(crate) use crate::subscriptions::{
    DrawHistoryExt as _, InterveningConditionRuntime as _, LibraryTimingRuntime as _,
    StepPlayerRuntime as _, SubscriptionRuntime as _, TriggerUsageExt as _,
    ZoneDetailsSubscriptionsExt as _,
};
pub(crate) use crate::triggers::TriggerStateExt as _;
pub(crate) use crate::EventStateExt as _;
pub(crate) use np_card_program::artifacts::cast_watch::SagaCastRiderExt as _;
