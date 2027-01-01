//! Capture source, attachment and combat facts at the phasing boundary.

use super::{
    Catalog, DamageSource, DamageTarget, EventError, EventId, EventKind, ObjectRef, SchedulerEvent,
    State, TriggerContext, bound_enlist_donor, damage_source_for_object, event_kind, matches,
};

/// Record the last known power only when a pending Enlist reads a phasing donor.
pub(super) fn phasing_enlisted_power(
    state: &State,
    catalog: &Catalog,
    phased_out: &[ObjectRef],
) -> Result<Vec<(ObjectRef, i32)>, EventError> {
    use crate::game::artifacts::EffectiveStat;
    if phased_out.is_empty() {
        return Ok(Vec::new());
    }
    let mut subjects = std::collections::BTreeSet::new();
    for entry in crate::game::scheduler::stack(state) {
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
        .chain(crate::game::scheduler::pending_trigger_frames(state))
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
            let power =
                crate::game::layers::read_target_stat(state, catalog, donor, EffectiveStat::Power)
                    .map_err(EventError::Dependency)?
                    .unwrap_or(0);
            Ok((donor, power))
        })
        .collect()
}

/// Seal damage characteristics immediately before phasing when a pending
/// attached-recipient effect will use the phased creature as its dealer.
pub(super) fn phasing_attached_damage_sources(
    state: &State,
    catalog: &Catalog,
    phased_out: &[ObjectRef],
) -> Result<Vec<DamageSource>, EventError> {
    use crate::game::artifacts::Operation;
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};

    if phased_out.is_empty() {
        return Ok(Vec::new());
    }
    let subject = |card: &str, ability: &str, context| {
        let TriggerContext::Damage { event } = context else {
            return None;
        };
        let observes = catalog.card(card)?.abilities.iter().any(|candidate| {
            candidate.id == ability
                && matches!(
                    candidate.instructions.as_slice(),
                    [Operation::DamageFromOccurrence {
                        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                        ..
                    }]
                )
        });
        if !observes {
            return None;
        }
        match event_kind(state, event)? {
            EventKind::Damage {
                target: DamageTarget::Object(object),
                dealt: 1..,
                ..
            } => Some(*object),
            _ => None,
        }
    };
    let mut subjects = std::collections::BTreeSet::new();
    for entry in crate::game::scheduler::stack(state) {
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
        .chain(crate::game::scheduler::pending_trigger_frames(state))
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
pub(crate) fn equipped_phasing_activation<'a>(
    state: &'a State,
    entry: &crate::game::scheduler::StackEntry,
) -> Option<(&'a super::super::Event, Option<ObjectRef>)> {
    use crate::game::scheduler::{SchedulerEvent, StackKind};
    if entry.object.kind != StackKind::ActivatedAbility {
        return None;
    }
    let activation = if entry.is_copy {
        super::super::journal(state)
            .iter()
            .rev()
            .find_map(|event| {
                matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack, controller, ..
            }) if *stack == entry.id && *controller == entry.object.controller)
                .then_some(event.cause)
                .flatten()
            })?
    } else {
        entry.action_announcement?
    };
    let event = super::super::event_at(state, activation)?;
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
pub(crate) fn copied_phase_trigger_event(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
) -> Option<EventId> {
    use crate::game::scheduler::{SchedulerEvent, StackKind};
    if !entry.is_copy || entry.object.kind != StackKind::TriggeredAbility {
        return None;
    }
    super::super::journal(state).iter().rev().find_map(|event| match &event.kind {
        EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared {
            stack, original, controller, targets,
        }) if *stack == entry.id && *original < entry.id
            && *controller == entry.object.controller && *targets == entry.object.targets =>
        {
            let parent = event.cause.and_then(|id| super::super::event_at(state, id))?;
            matches!(&parent.kind,
                EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if *stack == *original)
                .then_some(event.id)
        }
        _ => None,
    })
}
