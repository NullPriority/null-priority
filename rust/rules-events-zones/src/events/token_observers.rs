//! Creation observers use the committed token cohort, including its immutable
//! arrival characteristics. A copied permanent arriving by another route is not a creation.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{
    Cardinality, EventError, EventId, EventKind, SourceRoster, Subscription, Timing, Trigger,
    TriggerContext,
};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::state::{ObjectRef, SeatId, State, Zone};

fn observed_members(
    state: &State,
    event: EventId,
    subscription: &Subscription,
    controller: SeatId,
) -> Result<Vec<ObjectRef>, EventError> {
    let Timing::TokensCreated {
        creatures_only,
        first_this_turn,
    } = subscription.timing
    else {
        return Ok(Vec::new());
    };
    let Some(row) = super::event_at(state, event) else {
        return Ok(Vec::new());
    };
    let EventKind::TokensCreated {
        creator,
        turn_sequence,
        objects,
    } = &row.kind
    else {
        return Ok(Vec::new());
    };
    if subscription.source != SourceRoster::Battlefield || *creator != controller {
        return Ok(Vec::new());
    }
    if first_this_turn && super::journal(state).iter().take_while(|entry| entry.id < event)
        .any(|entry| matches!(entry.kind, EventKind::TokensCreated { creator: prior, turn_sequence: turn, .. }
            if prior == *creator && turn == *turn_sequence))
    {
        return Ok(Vec::new());
    }

    let first = row
        .cause
        .ok_or(EventError::Invalid("creation lost its first arrival"))?;
    let mut eligible = Vec::new();
    for &object in objects {
        let facts = super::journal(state)
            .iter()
            .filter(|entry| entry.id >= first && entry.id < event)
            .find_map(|entry| match &entry.kind {
                EventKind::ZoneChanged {
                    from: None,
                    origin: Zone::Outside,
                    to: Some(actual),
                    destination: Zone::Battlefield,
                    entry: Some(facts),
                    details: Some(details),
                    ..
                } if *actual == object && facts.reference == object && details.token => Some(facts),
                _ => None,
            })
            .ok_or(EventError::Invalid(
                "creation member lacks its sealed arrival",
            ))?;
        if !creatures_only || facts.has_type(CardType::Creature) {
            eligible.push(object);
            if subscription.cardinality == Cardinality::OneOrMore {
                break;
            }
        }
    }
    Ok(eligible)
}

pub fn discover(
    host: &dyn crate::host::EventsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    event: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    host.publish_timing_subscribers_with_read(
        state,
        catalog,
        event,
        &[Zone::Battlefield],
        &mut |state, subscription, observer| {
            Ok(
                observed_members(state, event, subscription, observer.controller)?
                    .into_iter()
                    .map(move |subject| TriggerContext::SubscribedZone { subject, event })
                    .collect(),
            )
        },
    )
}

pub fn matches_receipt(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    subscription: &Subscription,
) -> Result<bool, EventError> {
    let TriggerContext::SubscribedZone { subject, event } = trigger.context else {
        return Ok(false);
    };
    Ok(catalog.schema_version() >= 6
        && event == trigger.cause
        && observed_members(state, event, subscription, trigger.controller)?.contains(&subject))
}
