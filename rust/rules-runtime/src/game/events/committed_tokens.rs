//! Committed result observers share the same predicate for discovery and restore.
use super::{EventError, EventId, EventKind, SourceRoster, Subscription, Timing, TriggerContext, event_at};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, SeatId, State, Zone};

pub(super) fn observes(
    state: &State, catalog: &Catalog, cause: EventId, subscription: &Subscription, source: ObjectRef, controller: SeatId,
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
                Some(crate::game::artifacts::AbilityKind::Activated { activation })
                    if activation.cost.loyalty_delta.is_some()),
        _ => false,
    }
}

pub(crate) fn publish(state: &mut State, catalog: &Catalog, cause: EventId) -> Result<(), EventError> {
    super::occurrences::publish_timing_subscribers_with_read(
        state, catalog, cause, &[Zone::Battlefield], |state, _, subscription, observer| {
            Ok(observes(state, catalog, cause, subscription, observer.source, observer.controller)
                .then_some(TriggerContext::None))
        },
    )
}
