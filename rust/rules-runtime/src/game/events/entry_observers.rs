//! Name scope of an intervening condition bound to a particular entry.
//! Only the original battlefield object is excluded. The same physical card
//! returning as a new object, or now in the graveyard, can defeat the condition.
use super::{
    EventError, EventId, EventKind, InterveningCondition, TriggerContext, events_after,
    history::event_kind_at,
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

/// Extract the prior battlefield characteristics from a `ZoneChanged`
/// departure of `subject`. Returns `None` if the event is not a departure of
/// `subject`, `Some(None)` if it is a departure missing valid prior facts, or
/// `Some(Some(facts))` when valid prior facts are present.
fn battlefield_departure_details(
    kind: &EventKind,
    subject: ObjectRef,
) -> Option<Option<&CharacteristicFacts>> {
    let EventKind::ZoneChanged {
        origin: Zone::Battlefield,
        from: Some(from),
        details,
        ..
    } = kind
    else {
        return None;
    };
    if *from != subject {
        return None;
    }
    Some(
        details
            .as_ref()
            .and_then(|details| details.before.as_ref())
            .filter(|prior| prior.reference == subject && prior.zone == Zone::Battlefield),
    )
}

fn departure_name(state: &State, arrival: EventId, subject: ObjectRef) -> Result<&str, EventError> {
    for row in events_after(state, arrival) {
        if let Some(prior) = battlefield_departure_details(&row.kind, subject) {
            return prior.map(|prior| prior.name.as_str()).ok_or(EventError::Invalid(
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

fn has_conflicting_name(
    read: &CharacteristicRead<'_>,
    reference: ObjectRef,
    entrant: ObjectRef,
    name: &str,
    missing_message: &'static str,
) -> Result<bool, EventError> {
    let facts = read
        .current(reference)
        .map_err(EventError::Dependency)?
        .ok_or(EventError::Invalid(missing_message))?;
    Ok(conflicts(&facts, entrant, name))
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
        event_kind_at(state, event),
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
        if has_conflicting_name(
            &read,
            card.reference(),
            subject,
            name,
            "missing public battlefield characteristics",
        )? {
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
        if has_conflicting_name(
            &read,
            card.reference(),
            subject,
            name,
            "missing public graveyard characteristics",
        )? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn is_equipment_facts(facts: &CharacteristicFacts) -> bool {
    facts.has_type(CardType::Artifact)
        && facts
            .subtypes
            .iter()
            .any(|kind| kind.eq_ignore_ascii_case("equipment"))
}

/// Checks whether a permanent that just left the battlefield had at least one
/// Equipment attached to it at departure time, handling both still-live and
/// simultaneously departing Equipment via departure receipts and prior facts.
#[allow(dead_code)]
pub(super) fn departed_with_equipment(
    state: &State,
    catalog: &Catalog,
    subject: ObjectRef,
) -> Result<bool, EventError> {
    let Some(receipt) = state.events.departures.get(subject) else {
        return Ok(false);
    };
    let Some(attachments) = receipt.attachments() else {
        return Ok(false);
    };
    if attachments.attachments.is_empty() {
        return Ok(false);
    }
    let read = CharacteristicRead::new(state, catalog);
    for &attachment in &attachments.attachments {
        if let Some(current) = read.current(attachment).map_err(EventError::Dependency)?
            && current.zone == Zone::Battlefield
        {
            if is_equipment_facts(&current) {
                return Ok(true);
            }
            continue;
        }
        if let Some(departed) = state.events.departures.get(attachment) {
            if let Some(facts) = departed.effective()
                && is_equipment_facts(facts)
            {
                return Ok(true);
            }
            if event_kind_at(state, departed.event)
                .and_then(|kind| battlefield_departure_details(kind, attachment))
                .flatten()
                .is_some_and(is_equipment_facts)
            {
                return Ok(true);
            }
        }
    }
    Ok(false)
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
