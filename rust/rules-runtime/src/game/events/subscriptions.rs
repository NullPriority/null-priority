//! Thin shim forwarding to `np_rules_host_events::facades::subscriptions`.

use super::host_core::RuntimeEventsCoreHost as H;
use super::{EventError, EventId};
use crate::game::artifacts::Catalog;
use crate::game::layers::{CharacteristicFacts, MatchContext};
use crate::game::state::{ObjectRef, SeatId, State};
use np_rules_host_events::facades::subscriptions as f;
use std::collections::BTreeMap;

pub use np_card_program::event_spec::subscriptions::*;
pub use np_rules_events_core::subscriptions::{
    DrawHistoryExt, DrawMode, LibraryTimingRuntime, Observer, StepPlayerRuntime,
    SubscriptionContext, TriggerUsageExt, ZoneDetailsSubscriptionsExt, ZoneMember,
    is_first_postcombat_main_of_turn, match_actual_step, match_actual_step_in_state,
    matches_attachment_changed, matches_card_cycled, matches_counter_placed,
    matches_counter_removed, matches_cycled, matches_discard, matches_draw, matches_land_played,
    matches_self_became_monstrous, matches_self_exerted, matches_self_exploited,
};
pub use np_rules_state_data::events::subscriptions::{
    BoundMember, DrawCounts, DrawFacts, DrawHistory, EntryPaidMethod, PaidEntryCopyReceipt,
    TriggerUsage, UsageKey, ZoneDetails,
};

pub(crate) fn opponent_has_more_lands(state: &State, catalog: &Catalog, controller: SeatId) -> Result<bool, EventError> { f::opponent_has_more_lands(&H, state, catalog, controller) }
pub(crate) trait InterveningConditionRuntime { fn holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, EventError>; }
impl InterveningConditionRuntime for InterveningCondition {
    fn holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, EventError> { f::intervening_condition_holds(&H, self, state, catalog, context) }
}
pub(crate) trait SubscriptionRuntime { fn state_condition_holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, crate::game::wire::Error>; }
impl SubscriptionRuntime for Subscription {
    fn state_condition_holds(&self, state: &State, catalog: &Catalog, context: MatchContext) -> Result<bool, crate::game::wire::Error> { f::subscription_state_condition_holds(&H, self, state, catalog, context) }
}
pub fn match_zone_batch(subscription: &Subscription, observer: Observer, window: ObservationWindow, members: &[ZoneMember<'_>]) -> Result<Vec<SubscriptionContext>, EventError> { f::match_zone_batch(&H, subscription, observer, window, members) }
pub(super) fn match_zone_batch_with_counters<'a>(subscription: &Subscription, observer: Observer, window: ObservationWindow, members: &[ZoneMember<'_>], counters_before: impl Fn(EventId, ObjectRef) -> Option<&'a BTreeMap<String, u32>>) -> Result<Vec<SubscriptionContext>, EventError> { f::match_zone_batch_with_counters(&H, subscription, observer, window, members, counters_before) }
pub(super) fn matches_spell_cast_base(timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool { f::matches_spell_cast_base(&H, timing, source, controller, facts) }
pub(super) fn matches_spell_cast_base_with_state(state: &State, catalog: &Catalog, timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool { f::matches_spell_cast_base_with_state(&H, state, catalog, timing, source, controller, facts) }
pub fn matches_spell_cast_facts(timing: &Timing, source: ObjectRef, controller: SeatId, facts: &CharacteristicFacts) -> bool { f::matches_spell_cast_facts(&H, timing, source, controller, facts) }

#[cfg(test)]
mod tests;
