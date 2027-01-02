//! CR 702.112a. Observe the committed renowned status change.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{
    EventError, EventId, EventKind, EventsCoreHost, SourceRoster, Subscription, Timing, Trigger,
    TriggerContext,
};
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};

fn observes(
    subscription: &Subscription,
    source: ObjectRef,
    controller: SeatId,
    permanent: &CharacteristicFacts,
) -> bool {
    let Timing::Renowned { self_only } = subscription.timing else {
        return false;
    };
    subscription.source == SourceRoster::Battlefield
        && permanent.zone == Zone::Battlefield
        && permanent.controller == controller
        && if self_only {
            permanent.reference == source
        } else {
            permanent.has_type(CardType::Creature)
        }
}

pub fn publish(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    object: ObjectRef,
    cause: Option<EventId>,
) -> Result<(), EventError> {
    use np_card_program::artifacts::AbilityKind;
    if catalog.schema_version() < 6
        || !catalog.cards().any(|card| {
            card.all_face_abilities().any(|ability| {
                matches!(&ability.kind,
                    AbilityKind::Triggered { event } if event.subscriptions().iter()
                        .any(|sub| matches!(sub.timing, Timing::Renowned { .. }))
                )
            })
        })
    {
        return Ok(());
    }
    if !state.is_renowned(object)
        || super::journal(state).iter().any(|row| {
            matches!(&row.kind,
                EventKind::BecameRenowned { permanent } if permanent.reference == object
            )
        })
    {
        return Err(EventError::Invalid(
            "renown lacks a new committed status change",
        ));
    }
    let permanent = host
        .current_characteristics(state, catalog, object)
        .map_err(EventError::Dependency)?
        .filter(|facts| facts.zone == Zone::Battlefield)
        .ok_or(EventError::Invalid("renown lost its live permanent"))?;
    let kind = EventKind::BecameRenowned {
        permanent: permanent.clone(),
    };
    let event = if let Some(cause) = cause {
        super::emit_caused(state, cause, kind)?
    } else {
        super::emit(state, kind)?
    };
    let mut matcher = |_state: &State, _catalog: &Catalog, subscription: &Subscription, observer: super::subscriptions::Observer| {
        Ok(observes(
            subscription,
            observer.source,
            observer.controller,
            &permanent,
        )
        .then_some(TriggerContext::SubscribedZone {
            event,
            subject: object,
        }))
    };
    host.publish_timing_subscribers(state, catalog, event, &[Zone::Battlefield], &mut matcher)
}

pub fn matches_receipt(
    state: &State,
    trigger: &Trigger,
    subscription: &Subscription,
    source: ObjectRef,
) -> bool {
    let TriggerContext::SubscribedZone { event, subject } = trigger.context else {
        return false;
    };
    event == trigger.cause
        && matches!(super::event_at(state, event).map(|row| &row.kind),
        Some(EventKind::BecameRenowned { permanent }) if permanent.reference == subject
            && observes(subscription, source, trigger.controller, permanent))
}
