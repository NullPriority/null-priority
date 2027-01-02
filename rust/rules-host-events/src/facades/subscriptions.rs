//! Host-bound facade wrappers for `events::subscriptions`.

use std::collections::BTreeMap;

use np_card_program::event_spec::subscriptions::{ObservationWindow, Subscription, Timing};
use np_card_program::event_spec::InterveningCondition;
use np_rules_events_core::subscriptions::{Observer, SubscriptionContext, ZoneMember};
use np_rules_layers::MatchContext;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::state::{ObjectRef, SeatId, State};
use np_rules_state_data::wire::Error;

use crate::host_core::to_core_match_context;
use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
pub fn opponent_has_more_lands<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<bool, EventError> {
    np_rules_events_core::subscriptions::opponent_has_more_lands(host, state, catalog, controller)
}

#[inline]
pub fn intervening_condition_holds<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    condition: &InterveningCondition,
    state: &State,
    catalog: &Catalog,
    context: MatchContext,
) -> Result<bool, EventError> {
    np_rules_events_core::subscriptions::InterveningConditionRuntime::holds(
        condition,
        host,
        state,
        catalog,
        to_core_match_context(context),
    )
}

#[inline]
pub fn subscription_state_condition_holds<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    subscription: &Subscription,
    state: &State,
    catalog: &Catalog,
    context: MatchContext,
) -> Result<bool, Error> {
    np_rules_events_core::subscriptions::SubscriptionRuntime::state_condition_holds(
        subscription,
        host,
        state,
        catalog,
        to_core_match_context(context),
    )
}

#[inline]
pub fn match_zone_batch<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    subscription: &Subscription,
    observer: Observer,
    window: ObservationWindow,
    members: &[ZoneMember<'_>],
) -> Result<Vec<SubscriptionContext>, EventError> {
    np_rules_events_core::subscriptions::match_zone_batch(
        host,
        subscription,
        observer,
        window,
        members,
    )
}

#[inline]
pub fn match_zone_batch_with_counters<'a, C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    subscription: &Subscription,
    observer: Observer,
    window: ObservationWindow,
    members: &[ZoneMember<'_>],
    counters_before: impl Fn(EventId, ObjectRef) -> Option<&'a BTreeMap<String, u32>>,
) -> Result<Vec<SubscriptionContext>, EventError> {
    np_rules_events_core::subscriptions::match_zone_batch_with_counters(
        host,
        subscription,
        observer,
        window,
        members,
        counters_before,
    )
}

#[inline]
pub fn matches_spell_cast_base<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    np_rules_events_core::subscriptions::matches_spell_cast_base(
        host, timing, source, controller, facts,
    )
}

#[inline]
pub fn matches_spell_cast_base_with_state<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    np_rules_events_core::subscriptions::matches_spell_cast_base_with_state(
        host, state, catalog, timing, source, controller, facts,
    )
}

#[inline]
pub fn matches_spell_cast_facts<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    np_rules_events_core::subscriptions::matches_spell_cast_facts(
        host, timing, source, controller, facts,
    )
}
