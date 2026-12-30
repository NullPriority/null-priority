//! Name scope of an intervening condition bound to a particular entry.
//! Only the original battlefield object is excluded. The same physical card
//! returning as a new object, or now in the graveyard, can defeat the condition.
use super::{
    EventError, EventId, EventKind, InterveningCondition, TriggerContext, event_at, events_after,
};
use crate::game::artifacts::{AbilityKind, CardType, Catalog, TriggerEvent};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead};
use crate::game::scheduler;
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State, Zone};

/// Preserve departure facts only while an actual waiting or stacked trigger
/// can still ask about this incarnation. There is no second name cache.
pub(super) fn needs_departure_names(state: &State, catalog: &Catalog, subject: ObjectRef) -> bool {
    if catalog.schema_version() < 6 {
        return false;
    }
    let consumes = |context: &TriggerContext, id: &str| {
        matches!(context, TriggerContext::SubscribedZone { subject: bound, .. } if *bound == subject)
            && matches!(catalog.ability(id).map(|ability| &ability.kind),
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) })
                    if subscription.intervening == Some(InterveningCondition::EntrantNameAbsent))
    };
    state
        .events
        .triggers
        .waiting()
        .chain(scheduler::pending_trigger_frames(state))
        .any(|trigger| consumes(&trigger.context, &trigger.ability))
        || scheduler::stack(state).iter().any(|entry| {
            entry
                .object
                .program
                .ability
                .as_deref()
                .is_some_and(|id| consumes(&entry.trigger_context, id))
        })
}

fn departure_name(state: &State, arrival: EventId, subject: ObjectRef) -> Result<&str, EventError> {
    for row in events_after(state, arrival) {
        if let EventKind::ZoneChanged {
            origin: Zone::Battlefield,
            from: Some(from),
            details,
            ..
        } = &row.kind
            && *from == subject
        {
            return details
                .as_ref()
                .and_then(|details| details.before.as_ref())
                .filter(|prior| prior.reference == subject && prior.zone == Zone::Battlefield)
                .map(|prior| prior.name.as_str())
                .ok_or(EventError::Invalid(
                    "missing last public entrant characteristics",
                ));
        }
    }
    Err(EventError::Invalid(
        "entry lost its live object without a departure receipt",
    ))
}

fn shares_name(first: &str, second: &str) -> bool {
    first
        .split(" // ")
        .any(|part| !part.is_empty() && second.split(" // ").any(|other| part == other))
}

fn conflicts(facts: &CharacteristicFacts, entrant: ObjectRef, name: &str) -> bool {
    facts.reference != entrant
        && facts.has_type(CardType::Creature)
        && shares_name(name, &facts.name)
}

/// The event proves which incarnation was admitted. Its name is evaluated
/// again at resolution using the current object or its last public facts.
pub(super) fn entrant_name_absent(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    subject: ObjectRef,
    event: EventId,
    resolving: bool,
) -> Result<bool, EventError> {
    if !matches!(
        event_at(state, event).map(|row| &row.kind),
        Some(EventKind::ZoneChanged {
            origin, to: Some(arrival), destination: Zone::Battlefield,
            entry: Some(entry), details: Some(details), ..
        }) if *origin != Zone::Battlefield && *arrival == subject && !details.token
            && entry.reference == subject && entry.zone == Zone::Battlefield
            && entry.controller == controller && entry.has_type(CardType::Creature)
    ) {
        return Err(EventError::Invalid(
            "entry condition lost the original controlled creature",
        ));
    }
    state.player(controller)?;
    let read = CharacteristicRead::new(state, catalog);
    let current = read.current(subject).map_err(EventError::Dependency)?;
    let name = match current.as_ref() {
        Some(current) if current.zone == Zone::Battlefield => current.name.as_str(),
        _ if resolving => departure_name(state, event, subject)?,
        _ => return Err(EventError::Invalid("entry condition needs a live arrival")),
    };
    if name.is_empty() {
        return Ok(true);
    }
    // The relevant public scopes are different: controlled permanents and
    // owned graveyard cards. Never scan a hidden hand or library.
    for card in state.battlefield().filter(|card| {
        card.controller == controller
            && card.reference() != subject
            && !card.phased_out
            && !card.face_down
    }) {
        let facts = read
            .current(card.reference())
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid(
                "missing public battlefield characteristics",
            ))?;
        if conflicts(&facts, subject, name) {
            return Ok(false);
        }
    }
    for &id in state.objects_in(controller, Zone::Graveyard) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("missing graveyard object"))?;
        if card.owner != controller || card.zone != Zone::Graveyard {
            return Err(EventError::Invalid("graveyard membership changed"));
        }
        if card.kind != ObjectKind::Card || card.face_down || card.phased_out {
            continue;
        }
        let facts = read
            .current(card.reference())
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid(
                "missing public graveyard characteristics",
            ))?;
        if conflicts(&facts, subject, name) {
            return Ok(false);
        }
    }
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::shares_name;

    #[test]
    fn names_are_sets_of_exact_components_and_nameless_objects_never_match() {
        assert!(shares_name("Same", "Same"));
        assert!(shares_name("Left // Right", "Right // Other"));
        assert!(!shares_name("New", "Renew"));
        assert!(!shares_name("", ""));
        assert!(!shares_name("", "Named"));
    }
}
