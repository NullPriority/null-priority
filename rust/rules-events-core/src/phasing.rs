//! Capture source, attachment and combat facts at the phasing boundary.

use crate::ext_prelude::*;
use crate::history::{event_at, event_kind_at};
use crate::{
    Catalog, DamageSource, DamageTarget, Event, EventError, EventId, EventKind, ObjectRef, SeatId,
    State, TriggerContext, journal,
};
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef, EffectiveStat};
use np_card_program::artifacts::Operation;
use np_rules_state_data::scheduler::types::PendingKind;
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, StackKind};

fn pending_trigger_frames(state: &State) -> impl Iterator<Item = &crate::Trigger> {
    let (first, remaining) = match state.scheduler.pending.as_ref().map(|p| &p.kind) {
        Some(PendingKind::TriggerTarget {
            trigger, remaining, ..
        }) => (Some(trigger.as_ref()), remaining.as_slice()),
        Some(PendingKind::TriggerOrder { request, .. }) => (None, request.triggers.as_slice()),
        _ => (None, &[][..]),
    };
    first.into_iter().chain(remaining)
}

/// Record the last known power only when a pending Enlist reads a phasing donor.
pub fn phasing_enlisted_power(
    state: &State,
    catalog: &Catalog,
    phased_out: &[ObjectRef],
    mut bound_enlist_donor: impl FnMut(
        &State,
        &Catalog,
        EventId,
        ObjectRef,
        SeatId,
        &str,
        &str,
        bool,
    ) -> Option<ObjectRef>,
    mut read_target_stat: impl FnMut(
        &State,
        &Catalog,
        ObjectRef,
        EffectiveStat,
    ) -> Result<Option<i32>, np_rules_state_data::wire::Error>,
) -> Result<Vec<(ObjectRef, i32)>, EventError> {
    if phased_out.is_empty() {
        return Ok(Vec::new());
    }
    let mut subjects = std::collections::BTreeSet::new();
    for entry in &state.scheduler.stack {
        if let (Some(source), Some(ability), Some(occurrence)) = (
            entry.object.source,
            entry.object.program.ability.as_deref(),
            entry.trigger_occurrence,
        ) && let Some(donor) = bound_enlist_donor(
            state,
            catalog,
            occurrence.cause,
            source,
            entry.object.controller,
            &entry.object.program.card,
            ability,
            true,
        ) {
            subjects.insert(donor);
        }
    }
    for trigger in state
        .events
        .triggers
        .waiting()
        .chain(pending_trigger_frames(state))
    {
        if let Some(source) = trigger.source
            && let Some(donor) = bound_enlist_donor(
                state,
                catalog,
                trigger.cause,
                source,
                trigger.controller,
                &trigger.card,
                &trigger.ability,
                true,
            )
        {
            subjects.insert(donor);
        }
    }
    subjects
        .into_iter()
        .filter(|subject| phased_out.contains(subject))
        .map(|donor| {
            let power = read_target_stat(state, catalog, donor, EffectiveStat::Power)
                .map_err(EventError::Dependency)?
                .unwrap_or(0);
            Ok((donor, power))
        })
        .collect()
}

/// Seal damage characteristics immediately before phasing when a pending
/// attached-recipient effect will use the phased creature as its dealer.
pub fn phasing_attached_damage_sources(
    state: &State,
    catalog: &Catalog,
    phased_out: &[ObjectRef],
    mut damage_source_for_object: impl FnMut(
        &State,
        &Catalog,
        ObjectRef,
    ) -> Result<Option<DamageSource>, EventError>,
) -> Result<Vec<DamageSource>, EventError> {
    if phased_out.is_empty() {
        return Ok(Vec::new());
    }
    let subject = |card: &str, ability: &str, context| {
        let TriggerContext::Damage { event } = context else {
            return None;
        };
        let authored = catalog
            .card(card)?
            .abilities
            .iter()
            .find(|candidate| candidate.id == ability)?;
        match (authored.instructions.as_slice(), event_kind_at(state, event)?) {
            (
                [Operation::DamageFromOccurrence {
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                    ..
                }],
                EventKind::Damage {
                    target: DamageTarget::Object(object),
                    dealt: 1..,
                    ..
                },
            ) => Some(*object),
            (
                [Operation::RepeatCombatDamageToOtherOpponents],
                EventKind::Damage {
                    source,
                    target: DamageTarget::Player(_),
                    dealt: 1..,
                    combat: true,
                    ..
                },
            ) => source.object,
            _ => None,
        }
    };
    let mut subjects = std::collections::BTreeSet::new();
    for entry in &state.scheduler.stack {
        if let Some(ability) = entry.object.program.ability.as_deref()
            && let Some(object) =
                subject(&entry.object.program.card, ability, entry.trigger_context)
        {
            subjects.insert(object);
        }
    }
    for trigger in state
        .events
        .triggers
        .waiting()
        .chain(pending_trigger_frames(state))
    {
        if let Some(object) = subject(&trigger.card, &trigger.ability, trigger.context) {
            subjects.insert(object);
        }
    }
    subjects
        .into_iter()
        .filter(|object| phased_out.contains(object))
        .map(|object| {
            damage_source_for_object(state, catalog, object)?.ok_or(EventError::Invalid(
                "phasing lost its damaged creature's characteristics",
            ))
        })
        .collect()
}

/// Bind equipment information to the paid activation or its retained copy announcement.
pub fn equipped_phasing_activation<'a>(
    state: &'a State,
    entry: &StackEntry,
) -> Option<(&'a Event, Option<ObjectRef>)> {
    if entry.object.kind != StackKind::ActivatedAbility {
        return None;
    }
    let activation = if entry.is_copy {
        journal(state).iter().rev().find_map(|event| {
            matches!(
                &event.kind,
                EventKind::Scheduler(SchedulerEvent::StackAdded {
                    stack, controller, ..
                }) if *stack == entry.id && *controller == entry.object.controller
            )
            .then_some(event.cause)
            .flatten()
        })?
    } else {
        entry.action_announcement?
    };
    let event = event_at(state, activation)?;
    let EventKind::AbilityActivated {
        source,
        seat,
        ability,
        equipment_attachment: Some(snapshot),
        ..
    } = &event.kind
    else {
        return None;
    };
    (Some(*source) == entry.object.source
        && entry.object.program.ability.as_ref() == Some(ability)
        && (entry.is_copy || *seat == entry.object.controller))
        .then_some((event, snapshot.equipped))
}

/// Find the immutable announcement of a copied trigger whose phase-out resolves now.
pub fn copied_phase_trigger_event(state: &State, entry: &StackEntry) -> Option<EventId> {
    if !entry.is_copy || entry.object.kind != StackKind::TriggeredAbility {
        return None;
    }
    journal(state).iter().rev().find_map(|event| match &event.kind {
        EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared {
            stack,
            original,
            controller,
            targets,
        }) if *stack == entry.id
            && *original < entry.id
            && *controller == entry.object.controller
            && *targets == entry.object.targets =>
        {
            let parent = event.cause.and_then(|id| event_at(state, id))?;
            matches!(
                &parent.kind,
                EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. })
                    if *stack == *original
            )
            .then_some(event.id)
        }
        _ => None,
    })
}
