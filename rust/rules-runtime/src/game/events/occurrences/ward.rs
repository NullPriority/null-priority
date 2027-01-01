//! Publish Ward triggers and verify their exact targeting receipts.

use super::{
    EventError, EventId, EventKind, SchedulerEvent, SeatId, State, Trigger, TriggerContext,
    TriggerSpec, WARD_ABILITY, emit_caused, enqueue_discovery, event_at, event_kind_at, matches,
    reserve_event_ids,
};

pub(crate) fn publish_ward_triggers(
    state: &mut State,
    cause: EventId,
    against: crate::game::state::StackId,
    actor: SeatId,
    observed: Vec<crate::game::actions::PreparedWard>,
) -> Result<(), EventError> {
    if observed.is_empty() {
        return Ok(());
    }
    state.events.triggers.reserve_ids(observed.len())?;
    let event_count = observed
        .len()
        .checked_mul(2)
        .ok_or(EventError::Invalid("ward event count overflow"))?;
    reserve_event_ids(state, event_count, "ward event IDs exhausted")?;
    for ward in observed {
        let receipt = emit_caused(
            state,
            cause,
            EventKind::Scheduler(SchedulerEvent::WardObserved {
                against,
                actor,
                source: ward.source,
                controller: ward.controller,
                cost: ward.cost,
            }),
        )?;
        enqueue_discovery(
            state,
            receipt,
            TriggerSpec {
                source: Some(ward.source),
                controller: ward.controller,
                card: ward.card,
                ability: WARD_ABILITY.into(),
            },
            TriggerContext::Ward { against, actor },
            None,
        )?;
    }
    Ok(())
}

pub(crate) fn ward_receipt(
    state: &State,
    trigger: &Trigger,
) -> Option<crate::game::actions::WardPaymentCost> {
    let TriggerContext::Ward { against, actor } = trigger.context else {
        return None;
    };
    let source = trigger.source?;
    let row = event_at(state, trigger.cause)?;
    let EventKind::Scheduler(SchedulerEvent::WardObserved {
        against: observed_against,
        actor: observed_actor,
        source: observed_source,
        controller,
        cost,
    }) = &row.kind
    else {
        return None;
    };
    if against != *observed_against
        || actor != *observed_actor
        || source != *observed_source
        || actor == *controller
        || trigger.controller != *controller
        || trigger.ability != WARD_ABILITY
        || trigger.granted
        || trigger.source_damage.is_some()
        || !trigger.reflexive_body.is_empty()
        || trigger.reflexive_paid_x.is_some()
        || !state.recognized_incarnation(source)
        || state.retained_object_definition(source.id) != Some(trigger.card.as_str())
    {
        return None;
    }
    let parent = event_at(state, row.cause?)?;
    let action_matches = match &parent.kind {
        EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, disclosure }) => {
            let targets = if let Some(cast) = parent.cause.and_then(|cause| event_at(state, cause))
                && let EventKind::SpellCast { targets, .. } = &cast.kind
            {
                Some(targets)
            } else if let Some(crate::game::scheduler::StackDisclosureBasis::PublicActivation { event }) =
                disclosure.as_ref().map(|public| public.basis)
                && let Some(EventKind::AbilityActivated { targets, .. }) = event_kind_at(state, event)
            {
                Some(targets)
            } else {
                parent.id.0.checked_sub(1).and_then(|id| match event_kind_at(state, EventId(id)) {
                    Some(EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, targets, .. }
                        | SchedulerEvent::TriggerCopyDeclared { stack, targets, .. })) if *stack == against => Some(targets),
                    _ => None,
                })
            };
            against == *stack && actor == *controller
                && targets.is_none_or(|targets| targets.contains(
                    &crate::game::wire::Target::Object { object: source }
                ))
        }
        EventKind::Scheduler(SchedulerEvent::SpellTargetChanged { stack, replacement, .. }
            | SchedulerEvent::StackSingleTargetChanged { stack, replacement, .. }) =>
            against == *stack && *replacement == (crate::game::wire::Target::Object { object: source })
            && super::super::journal(state).iter().take_while(|event| event.id < parent.id).any(|event| {
                matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, .. })
                    if stack == against && controller == actor)
            }),
        EventKind::Scheduler(SchedulerEvent::StackTargetsChanged { stack, previous, replacements, .. }) =>
            against == *stack
                && !previous.contains(&(crate::game::wire::Target::Object { object: source }))
                && replacements.contains(&(crate::game::wire::Target::Object { object: source }))
                && super::super::journal(state).iter().take_while(|event| event.id < parent.id).any(|event| {
                    matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, .. })
                        if stack == against && controller == actor)
                }),
        _ => false,
    };
    let discovery = event_at(state, trigger.discovery?)?;
    if !action_matches
        || discovery.cause != Some(row.id)
        || !matches!(&discovery.kind, EventKind::TriggerDiscovered { occurrence } if occurrence == trigger)
    {
        return None;
    }
    Some(*cost)
}
