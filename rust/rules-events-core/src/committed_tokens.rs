//! Committed result observers share the same predicate for discovery and restore.
#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EventError, EventId, EventKind, EventsCoreHost, SourceRoster, Subscription, Timing, TriggerContext, event_at};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};

pub fn observes(
    state: &State, catalog: &Catalog, cause: EventId, subscription: &Subscription, _source: ObjectRef, controller: SeatId,
) -> bool {
    if subscription.source != SourceRoster::Battlefield {
        return false;
    }
    let Some(row) = event_at(state, cause) else { return false; };
    match (&subscription.timing, &row.kind) {
        (Timing::CastOutsideOwnHand, EventKind::SpellCast { seat, source, origin, facts: Some(facts), .. }) =>
            *seat == controller && facts.controller == controller && facts.reference == *source
                && (*origin != Zone::Hand || state.retained_object_owner(source.id).is_some_and(|owner| owner != controller)),
        (Timing::CastFromExile, EventKind::SpellCast {
            seat, source, origin: Zone::Exile, facts: Some(facts), ..
        }) => *seat == controller && facts.controller == controller && facts.reference == *source,
        (Timing::ControllerRolledDice, EventKind::DieRolled { roller, sides, result, .. }) =>
            *roller == controller && *sides > 0 && (1..=*sides).contains(result) && row.cause.is_some(),
        (Timing::ControllerActivatedLoyalty, EventKind::AbilityActivated { seat, ability, .. }) =>
            *seat == controller && matches!(catalog.ability(ability).map(|ability| &ability.kind),
                Some(np_card_program::artifacts::AbilityKind::Activated { activation })
                    if activation.cost.loyalty_delta.is_some()),
        _ => false,
    }
}

pub fn publish(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    cause: EventId,
) -> Result<(), EventError> {
    let mut matcher = |state: &State, catalog: &Catalog, subscription: &Subscription, observer: super::subscriptions::Observer| {
        Ok(observes(state, catalog, cause, subscription, observer.source, observer.controller)
            .then_some(TriggerContext::None))
    };
    host.publish_timing_subscribers(state, catalog, cause, &[Zone::Battlefield], &mut matcher)
}
