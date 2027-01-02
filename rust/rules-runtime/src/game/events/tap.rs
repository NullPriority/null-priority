//! Thin shim forwarding to np_rules_events_domains::tap.

use crate::game::artifacts::cost::CostSlotId;
use super::{EventError, EventId, Subscription, Trigger};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, SeatId, State};

pub use np_card_program::event_spec::TapManaScope;
pub use np_rules_state_data::events::tap::{CommittedTapCause, SelectedTapPayment};
pub use np_rules_events_domains::tap::{TapManaScopeRuntime, TapPlan};
pub use np_rules_events_domains::tap::append_committed_tap;
pub use np_rules_events_domains::tap::validate_selected_tap_payment;
pub use np_rules_events_domains::tap::has_tap_observers;

pub fn attached_untap_prohibited(state: &State, catalog: &Catalog, object: ObjectRef) -> Result<bool, crate::game::wire::Error> {
    np_rules_events_domains::tap::attached_untap_prohibited(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, object)
}
pub fn pay_selected_tap(state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16) -> Result<EventId, EventError> {
    np_rules_events_domains::tap::pay_selected_tap(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, object, payer, ability, slot, occurrence)
}
pub fn pay_temporary_activation_tap(state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str) -> Result<EventId, EventError> {
    np_rules_events_domains::tap::pay_temporary_activation_tap(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, object, payer, ability)
}
pub fn pay_power_cost_tap(state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str, permanent: ObjectRef, saddle: bool, occurrence: u16) -> Result<EventId, EventError> {
    np_rules_events_domains::tap::pay_power_cost_tap(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, object, payer, ability, permanent, saddle, occurrence)
}
pub fn publish_tap_observers(state: &mut State, catalog: &Catalog, event: EventId, plan: &TapPlan, cause: CommittedTapCause) -> Result<bool, EventError> {
    np_rules_events_domains::tap::publish_tap_observers(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, event, plan, cause)
}
pub fn validate_tap_subscription(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &Subscription,
    source: ObjectRef,
) -> bool {
    np_rules_events_domains::tap::validate_tap_subscription(
        state,
        catalog,
        &super::host_domains::RuntimeEventsDomainsHost,
        trigger,
        subscription,
        source,
    )
}
pub fn commit_ordinary_tap(state: &mut State, catalog: &Catalog, object: ObjectRef, tapped: bool, cause: CommittedTapCause) -> Result<Option<EventId>, EventError> {
    np_rules_events_domains::tap::commit_ordinary_tap(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, object, tapped, cause)
}
pub fn commit_ordinary_taps(state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool, cause: CommittedTapCause) -> Result<Vec<EventId>, EventError> {
    np_rules_events_domains::tap::commit_ordinary_taps(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, objects, tapped, cause)
}
pub fn commit_public_tap_state_snapshot(state: &mut State, catalog: &Catalog, objects: &[ObjectRef], tapped: bool) -> Result<Vec<EventId>, EventError> {
    np_rules_events_domains::tap::commit_public_tap_state_snapshot(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, objects, tapped)
}
