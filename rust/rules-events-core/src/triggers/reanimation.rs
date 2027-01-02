//! Exact return receipts shared by delayed departure and leave-to-exile replacement.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::registered_firing;
use crate::host::EventsCoreHost;
use np_card_program::artifacts::instruction::{DelayedFixedObjectAction, ReanimateDelayedDeparture, ReanimateEndStep};
use np_card_program::artifacts::reanimation_departure::{companion_id, departure, parent_operation};
use np_card_program::artifacts::{InstructionPath, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::effects::delayed::DelayedTrigger;
use crate::{self as events, DelayClock, DelayRepetition, DelayedRegistration, EventError, EventId,
    EventKind, TriggerContext, TriggerSpec, ZoneArrival};
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, State, Zone};
use np_rules_state_data::wire::Target;
use std::collections::BTreeSet;

const INVALID: EventError = EventError::Invalid("reanimation departure lost its exact resolving arrival");

pub fn register_departure(
    host: &dyn EventsCoreHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    arrival: &ZoneArrival,
    delay: ReanimateDelayedDeparture,
) -> Result<(), EventError> {
    let resolution = host.effect_cause(entry).ok_or(INVALID)?;
    let source = entry.object.source.ok_or(INVALID)?;
    let parent = entry.object.program.ability.as_deref().ok_or(INVALID)?;
    let controller = entry.object.controller;
    if arrival.destination != Zone::Battlefield
        || !state.object(arrival.object).is_ok_and(|card|
            card.zone == Zone::Battlefield && card.controller == controller && !card.phased_out)
    {
        return Err(INVALID);
    }
    let cause = events::emit_caused(
        state,
        arrival.event,
        EventKind::Scheduler(SchedulerEvent::ReanimationDepartureRegistered {
            stack: entry.id,
            resolution,
            path: path.clone(),
            controllers_next: delay.end_step == ReanimateEndStep::ControllersNext,
            exile_on_leave: delay.exile_on_leave,
        }),
    )?;
    let spec = TriggerSpec {
        source: Some(source),
        controller,
        card: entry.object.program.card.clone(),
        ability: companion_id(parent, delay.departure),
    };
    let clock = DelayClock::EndStep { turn: state.turn_sequence() };
    events::schedule_registered_trigger(host, state, catalog, clock, spec, cause, DelayedRegistration {
        repetition: DelayRepetition::Once,
        expires_turn: None,
        referred: vec![arrival.object],
    })?;
    Ok(())
}

pub fn is_receipt(state: &State, event: EventId) -> bool {
    events::event_at(state, event).is_some_and(|row| matches!(
        row.kind, EventKind::Scheduler(SchedulerEvent::ReanimationDepartureRegistered { .. })
    ))
}

pub fn validate_registration(
    state: &State, catalog: &Catalog, row: &DelayedTrigger,
) -> Result<(), EventError> {
    let generated = catalog.reanimation_companion(&row.spec.card, &row.spec.ability).is_some();
    if !is_receipt(state, row.cause) {
        if generated {
            return Err(INVALID);
        }
        return Ok(());
    }
    if !generated || !row.exact_reanimation_registration() {
        return Err(INVALID);
    }
    let receipt = events::event_at(state, row.cause).ok_or(INVALID)?;
    let EventKind::Scheduler(SchedulerEvent::ReanimationDepartureRegistered {
        stack, resolution, path, controllers_next, exile_on_leave,
    }) = &receipt.kind else { return Err(INVALID); };
    let arrival = receipt.cause.and_then(|event| events::event_at(state, event)).ok_or(INVALID)?;
    let EventKind::ZoneChanged {
        from: Some(previous), origin: Zone::Graveyard, to: Some(object),
        destination: Zone::Battlefield, details: Some(details), ..
    } = &arrival.kind else { return Err(INVALID); };
    if arrival.cause != Some(*resolution) || arrival.id <= *resolution || arrival.id >= receipt.id
        || details.departing_controller() != Some(row.spec.controller) || details.token
        || previous.id != object.id || previous.incarnation.checked_add(1) != Some(object.incarnation)
        || row.referred() != [*object]
    {
        return Err(INVALID);
    }
    let parent_event = events::event_at(state, *resolution).ok_or(INVALID)?;
    let (parent, source, controller, targets) = match &parent_event.kind {
        EventKind::SpellCast { ability, source, seat, targets, .. }
        | EventKind::AbilityActivated { ability, source, seat, targets, .. } =>
            (ability, Some(*source), *seat, targets.as_slice()),
        EventKind::TriggerDiscovered { occurrence } => {
            let mut declarations = events::events_after(state, *resolution).iter()
                .take_while(|event| event.id < arrival.id)
                .filter_map(|event| match &event.kind {
                    EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                        stack: declared_stack, occurrence: declared, controller, targets, ..
                    }) if stack == declared_stack && declared.discovery == Some(*resolution) && declared.id == occurrence.id
                        && declared.cause == occurrence.cause && *controller == occurrence.controller
                        => Some(targets.as_slice()),
                    _ => None,
                });
            let targets = declarations.next().ok_or(INVALID)?;
            if declarations.next().is_some() || occurrence.card != row.spec.card {
                return Err(INVALID);
            }
            (&occurrence.ability, occurrence.source, occurrence.controller, targets)
        }
        _ => return Err(INVALID),
    };
    if source != row.spec.source || controller != row.spec.controller
        || !catalog.card_for_ability(parent).is_some_and(|card| card.id == row.spec.card)
    {
        return Err(INVALID);
    }
    let placement = events::events_after(state, *resolution).iter()
        .take_while(|event| event.id < arrival.id)
        .find(|event| matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: placed, controller: actor, disclosure, ..
        }) if placed == stack && *actor == controller
            && match &parent_event.kind {
                EventKind::SpellCast { .. } | EventKind::AbilityActivated { .. } =>
                    disclosure.as_ref().is_some_and(|public| Some(public.source) == source
                        && public.program.card == row.spec.card
                        && public.program.ability.as_ref() == Some(parent)),
                EventKind::TriggerDiscovered { occurrence } => event.cause == Some(occurrence.cause),
                _ => false,
            }
        )).ok_or(INVALID)?;
    let mut targets = targets.to_vec();
    for change in events::events_after(state, placement.id).iter().take_while(|event| event.id < arrival.id) {
        match &change.kind {
            EventKind::Scheduler(SchedulerEvent::SpellTargetChanged { stack: affected, previous, replacement, .. }
                | SchedulerEvent::StackSingleTargetChanged { stack: affected, previous, replacement, .. })
                if affected == stack => {
                if targets.as_slice() != std::slice::from_ref(previous) {
                    return Err(INVALID);
                }
                targets = vec![replacement.clone()];
            }
            EventKind::Scheduler(SchedulerEvent::StackTargetsChanged { stack: affected, previous, replacements, .. })
                if affected == stack => {
                if targets != *previous { return Err(INVALID); }
                targets.clone_from(replacements);
            }
            _ => {}
        }
    }
    let operation = catalog.ability(parent)
        .and_then(|ability| parent_operation(ability, path)).ok_or(INVALID)?;
    let expected = departure(operation).ok_or(INVALID)?;
    let stamp = events::event_time(state, receipt.id).ok_or(INVALID)?;
    if events::event_time(state, arrival.id) != Some(stamp)
        || *exile_on_leave != expected.exile_on_leave
        || row.spec.ability != companion_id(parent, expected.departure)
        || *controllers_next != (expected.end_step == ReanimateEndStep::ControllersNext)
        || row.clock != (DelayClock::EndStep { turn: stamp.turn_sequence })
    {
        return Err(INVALID);
    }
    match operation {
        Operation::ReanimateWithFollowup { target, .. }
            if targets.get(usize::from(*target)) == Some(&Target::Object { object: *previous }) => {}
        Operation::ReanimateControllerGraveyardTop { .. }
            if details.committed_owner() == Some(controller) => {}
        _ => return Err(INVALID),
    }
    Ok(())
}

pub fn validate_history(
    host: &dyn EventsCoreHost,
    state: &State, catalog: &Catalog, delays: &[DelayedTrigger],
) -> Result<(), EventError> {
    let mut receipts = BTreeSet::new();
    let mut arrivals = BTreeSet::new();
    for delay in delays {
        validate_registration(state, catalog, delay)?;
        if is_receipt(state, delay.cause)
            && (!host.delayed_valid_reanimation_cut(delay, state) || !receipts.insert(delay.cause)
                || !arrivals.insert(events::event_at(state, delay.cause).and_then(|row| row.cause)))
        {
            return Err(INVALID);
        }
    }
    for row in events::journal(state) {
        if matches!(row.kind, EventKind::Scheduler(SchedulerEvent::ReanimationDepartureRegistered { .. }))
            && !receipts.contains(&row.id)
        {
            return Err(INVALID);
        }
    }
    Ok(())
}

pub fn bound_departure(
    host: &dyn EventsCoreHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, expected: DelayedFixedObjectAction,
) -> Result<ObjectRef, EventError> {
    let TriggerContext::Delayed { event } = entry.trigger_context else { return Err(INVALID); };
    let (delay, _) = registered_firing(host, state, event).ok_or(INVALID)?;
    validate_registration(state, catalog, delay)?;
    let [object] = delay.referred() else { return Err(INVALID); };
    let definition = catalog.reanimation_companion(&delay.spec.card, &delay.spec.ability).ok_or(INVALID)?;
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        || entry.object.controller != delay.spec.controller || entry.object.source != delay.spec.source
        || entry.object.program.card != delay.spec.card
        || entry.object.program.ability.as_deref() != Some(delay.spec.ability.as_str())
        || !matches!(&definition.instructions[..], [Operation::ApplyDelayedReferredObject { action }] if *action == expected)
    {
        return Err(INVALID);
    }
    Ok(*object)
}

pub fn has_leave_to_exile(state: &State, object: ObjectRef) -> bool {
    state.events.triggers.delayed.iter().any(|delay|
        delay.referred() == [object] && events::event_at(state, delay.cause).is_some_and(|row|
            matches!(row.kind, EventKind::Scheduler(SchedulerEvent::ReanimationDepartureRegistered {
                exile_on_leave: true, ..
            }))))
}
