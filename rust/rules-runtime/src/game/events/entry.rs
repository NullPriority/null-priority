//! Publish the applied quantity and observers of an actual entering counter result.

use super::{EventError, EventId, EventKind, counter_name, emit_caused, event_at};
use crate::game::artifacts::{Catalog, CounterKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};

pub(super) fn record_entry_counters(
    state: &mut State,
    arrived: ObjectRef,
    event: EventId,
    counter: CounterKind,
    amount: u32,
) -> Result<(), EventError> {
    if amount == 0 {
        return Ok(());
    }
    // CR 614.1c / 122.6: an entering permanent's controller puts its entry counters on it.
    let actor = state.object(arrived).ok().map(|card| card.controller);
    emit_caused(
        state,
        event,
        EventKind::CounterPlaced {
            subject: arrived,
            counter: counter_name(counter).into(),
            amount,
            actor,
            was_creature: None,
            recipient_controller: None,
        },
    )?;
    Ok(())
}

/// Emit `CounterPlaced` for an entry counter and notify `Timing::CounterPlaced`
/// observers (including Saga lore chapter triggers, Battle defense counters, and
/// Planeswalker loyalty counters).
#[allow(dead_code)]
pub(super) fn record_entry_counters_with_catalog(
    state: &mut State,
    catalog: &Catalog,
    arrived: ObjectRef,
    event: EventId,
    counter: CounterKind,
    amount: u32,
) -> Result<Option<EventId>, EventError> {
    if amount == 0 {
        return Ok(None);
    }
    if event_at(state, event).is_none() {
        return Err(EventError::Invalid(
            "entry counter lacks its committed arrival event",
        ));
    }
    let name = counter_name(counter);
    // CR 614.1c / 122.6: an entering permanent's controller puts its entry counters on it.
    let actor = state.object(arrived).ok().map(|card| card.controller);
    let was_creature = super::counters::placement_creature_fact(state, catalog, arrived)?;
    let placed = emit_caused(
        state,
        event,
        EventKind::CounterPlaced {
            subject: arrived,
            counter: name.into(),
            amount,
            actor,
            was_creature,
            recipient_controller: actor,
        },
    )?;
    super::occurrences::discover_counter_placed(state, catalog, placed, arrived, name, amount)?;
    Ok(Some(placed))
}

/// Emit and discover `intrinsic_entry` counters for a face-up, phased-in
/// arrival (Planeswalker loyalty, Battle defense, Saga lore). Rejects
/// face-down and phased-out arrivals per CR 708.2 / CR 702.26.
#[allow(dead_code)]
pub(super) fn apply_intrinsic_entry_counters(
    state: &mut State,
    catalog: &Catalog,
    arrived: ObjectRef,
    entry_event: EventId,
    counters: &[(CounterKind, u32)],
) -> Result<Vec<EventId>, EventError> {
    let form = super::entry_observers::classify_entry_form(state, catalog, arrived)?;
    if matches!(
        form,
        super::entry_observers::EntryForm::FaceDown(_)
            | super::entry_observers::EntryForm::PhasedOut
    ) {
        return Err(EventError::Invalid(
            "intrinsic entry counters do not apply to a face-down or phased-out arrival",
        ));
    }
    let mut emitted = Vec::with_capacity(counters.len());
    for &(counter, amount) in counters {
        if let Some(event) =
            record_entry_counters_with_catalog(state, catalog, arrived, entry_event, counter, amount)?
        {
            emitted.push(event);
        }
    }
    Ok(emitted)
}

/// Assign an entering Battle's initial protector after verifying its committed
/// battlefield arrival event and live eligible opponent status (CR 310.8).
#[allow(dead_code)]
pub(super) fn assign_battle_entry_protector(
    state: &mut State,
    catalog: &Catalog,
    arrived: ObjectRef,
    entry_event: EventId,
    protector: SeatId,
) -> Result<(), EventError> {
    let Some(EventKind::ZoneChanged {
        destination: Zone::Battlefield,
        to: Some(to),
        ..
    }) = event_at(state, entry_event).map(|row| &row.kind)
    else {
        return Err(EventError::Invalid(
            "Battle protector assignment lacks its battlefield arrival event",
        ));
    };
    if *to != arrived {
        return Err(EventError::Invalid(
            "Battle protector assignment does not match the arrival object",
        ));
    }
    let form = super::entry_observers::classify_entry_form(state, catalog, arrived)?;
    if matches!(
        form,
        super::entry_observers::EntryForm::FaceDown(_)
            | super::entry_observers::EntryForm::PhasedOut
    ) {
        return Err(EventError::Invalid(
            "Battle protector cannot be assigned to a face-down or phased-out arrival",
        ));
    }
    state.set_battle_protector(catalog, arrived, protector)?;
    Ok(())
}
