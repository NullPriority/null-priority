//! Publish the applied quantity and observers of an actual entering counter result.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EventError, EventId, EventKind, EventsCoreHost, counter_name, emit_caused, event_at};
use np_card_program::artifacts::CounterKind;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};

pub fn record_entry_counters(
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
pub fn record_entry_counters_with_catalog(
    host: &dyn EventsCoreHost,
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
    let was_creature = host.counter_placement_creature_fact(state, catalog, arrived)?;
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
    host.discover_counter_placed(state, catalog, placed, arrived, name, amount)?;
    Ok(Some(placed))
}

/// Emit and discover `intrinsic_entry` counters for a face-up, phased-in
/// arrival (Planeswalker loyalty, Battle defense, Saga lore). Rejects
/// face-down and phased-out arrivals per CR 708.2 / CR 702.26.
#[allow(dead_code)]
pub fn apply_intrinsic_entry_counters(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    arrived: ObjectRef,
    entry_event: EventId,
    counters: &[(CounterKind, u32)],
) -> Result<Vec<EventId>, EventError> {
    if host.is_face_down_or_phased_out_entry(state, catalog, arrived)? {
        return Err(EventError::Invalid(
            "intrinsic entry counters do not apply to a face-down or phased-out arrival",
        ));
    }
    let mut emitted = Vec::with_capacity(counters.len());
    for &(counter, amount) in counters {
        if let Some(event) = record_entry_counters_with_catalog(
            host,
            state,
            catalog,
            arrived,
            entry_event,
            counter,
            amount,
        )? {
            emitted.push(event);
        }
    }
    Ok(emitted)
}

/// Assign an entering Battle's initial protector after verifying its committed
/// battlefield arrival event and live eligible opponent status (CR 310.8).
#[allow(dead_code)]
pub fn assign_battle_entry_protector(
    host: &dyn EventsCoreHost,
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
    if host.is_face_down_or_phased_out_entry(state, catalog, arrived)? {
        return Err(EventError::Invalid(
            "Battle protector cannot be assigned to a face-down or phased-out arrival",
        ));
    }
    host.set_battle_protector(state, catalog, arrived, protector)?;
    Ok(())
}
