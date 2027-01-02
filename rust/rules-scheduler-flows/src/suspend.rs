//! Fixed, source-bound Suspend lifecycle (CR 702.62).
#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::child_cast::{self, ChildAuthority, ChildRequest};
use super::{
    NativeDecisionReceipt, PendingKind, SchedulerEvent, StackEntry, StackKind, Step,
    invalid_state, stack, turn,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardLayout, CardType, Catalog, CounterKind,
};
use crate::game::events::{self, EventError, EventId, EventKind, Trigger, TriggerContext};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection};
use crate::host::{PaymentQuote, SchedulerFlowsHost, Work};

pub fn is_permission(ability: &AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::CastPermission { permission }
        if permission.suspend_time_counters().is_some_and(|count| count > 0))
}

pub fn permission<'a>(
    host: &dyn SchedulerFlowsHost,
    catalog: &'a Catalog,
    definition: &str,
) -> Option<&'a AbilityDefinition> {
    let card = catalog.card(definition)?;
    if catalog.schema_version() != 6
        || card.layout != CardLayout::Single
        || card.secondary_face.is_some()
        || !(card.has_type(CardType::Instant) || card.has_type(CardType::Sorcery)
            || card.has_type(CardType::Creature))
        || card
            .spell_ability()
            .is_none_or(|spell| !host.child_cast_supports_declarations(catalog, spell))
    {
        return None;
    }
    let mut declarations = card
        .abilities
        .iter()
        .filter(|ability| is_permission(ability));
    let selected = declarations.next()?;
    declarations.next().is_none().then_some(selected)
}

fn printed_count(host: &dyn SchedulerFlowsHost, catalog: &Catalog, state: &State, source: ObjectRef) -> Option<u16> {
    let object = state.object(source).ok()?;
    let AbilityKind::CastPermission { permission } = &permission(host, catalog, &object.definition)?.kind
    else {
        return None;
    };
    permission.suspend_time_counters()
}

pub fn hand_timing(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    source: ObjectRef,
) -> Result<bool, Error> {
    if catalog.schema_version() != 6
        || !host.uses_native_mana_receipts(state)
        || turn(state).priority != Some(actor)
        || host.stack_has_split_second(catalog, state)
        || !host.uses_native_prepayment_placement(state)
    {
        return Ok(false);
    }
    let object = state.object(source)?;
    if object.zone != Zone::Hand
        || object.owner != actor
        || object.face_down
        || object.physical.is_none()
        || printed_count(host, catalog, state, source).is_none()
        || (catalog.card(&object.definition).is_some_and(|definition| definition.has_type(CardType::Creature))
            && state.rules_profile().state_modes().control_history
                != crate::game::state::ControlHistoryMode::Continuity)
    {
        return Ok(false);
    }
    let definition = catalog
        .card(&object.definition)
        .ok_or_else(|| invalid_state("Suspend source lacks its catalog definition"))?;
    host.suspend_hand_opportunity(state, catalog, actor, object, definition)
}

/// Apply the printed time-counter amount to the new, already authorized public
/// exile incarnation, using the same transition owner as external time effects.
pub fn finish_exile(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    source: ObjectRef,
    cause: events::EventId,
) -> Result<(), Error> {
    if !host.has_live_suspended(state, actor, source)
        || state.counter_kind_count(source, CounterKind::Time)? != 0
    {
        return Err(invalid_state(
            "Suspend no longer has its exact exile incarnation",
        ));
    }
    let count = printed_count(host, catalog, state, source)
        .ok_or_else(|| invalid_state("Suspend no longer has a unique fixed time count"))?;
    host.place_time_counters(state, catalog, source, u32::from(count), false, cause, actor)
}

pub fn upkeep_candidates(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    active: SeatId,
) -> Vec<(ObjectRef, u32)> {
    if events::has_event_time(state) {
        super::turn::suspend_upkeep_candidates(host, state, active)
            .into_iter()
            .filter(|(source, _)| {
                host.exile_designation(state, *source)
                    .is_some_and(|row| row.action_event.is_some())
            })
            .collect()
    } else {
        Vec::new()
    }
}

pub fn is_entry(host: &dyn SchedulerFlowsHost, catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.object.kind == StackKind::TriggeredAbility
        && permission(host, catalog, &entry.object.program.card)
            .is_some_and(|ability| entry.object.program.ability.as_ref() == Some(&ability.id))
}

fn time_count_at(state: &State, source: ObjectRef, limit: EventId) -> Option<(u32, u32)> {
    let mut count: u32 = 0;
    let mut before = 0;
    for row in events::events_after(state, EventId(0))
        .iter()
        .take_while(|row| row.id <= limit)
    {
        before = count;
        match &row.kind {
            EventKind::CounterPlaced {
                subject,
                counter,
                amount,
                ..
            } if *subject == source && counter == "time" => {
                count = count.checked_add(*amount)?;
            }
            EventKind::CounterRemoved {
                subject,
                counter,
                amount,
                ..
            } if *subject == source && counter == "time" => {
                count = count.checked_sub(*amount)?;
            }
            _ => {}
        }
    }
    Some((before, count))
}

pub fn validate_trigger(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    let invalid =
        || EventError::Invalid("Suspend occurrence has no matching exile or counter history");
    let source = trigger.source.ok_or_else(invalid)?;
    let former = ObjectRef {
        id: source.id,
        incarnation: source.incarnation.checked_sub(1).ok_or_else(invalid)?,
    };
    let departure = events::departure(state, former).ok_or_else(invalid)?;
    if permission(host, catalog, &trigger.card).is_none_or(|ability| ability.id != trigger.ability)
        || trigger.granted
        || trigger.source_damage.is_some()
        || !trigger.reflexive_body.is_empty()
        || trigger.reflexive_paid_x.is_some()
        || departure.arrival != source
        || departure.before.origin != Zone::Hand
        || departure.destination != Zone::Exile
        || departure.before.definition != trigger.card
        || departure.before.owner != trigger.controller
        || departure.event >= trigger.cause
        || !matches!(events::event_at(state, departure.event).map(|row| &row.kind),
            Some(EventKind::ZoneChanged { to: Some(to), destination: Zone::Exile, .. })
                if *to == source)
        || events::departure(state, source).is_some_and(|row| row.event <= trigger.cause)
    {
        return Err(invalid());
    }

    let mut actions = events::events_after(state, departure.event)
        .iter()
        .take_while(|row| row.id < trigger.cause)
        .filter(|row| {
            row.cause == Some(departure.event)
                && host.validate_suspend_action(
                    state,
                    catalog,
                    source,
                    trigger.controller,
                    &trigger.card,
                    row.id,
                    trigger.cause,
                )
        });
    if actions.next().is_none() || actions.next().is_some() {
        return Err(invalid());
    }
    let Some((before, after)) = time_count_at(state, source, trigger.cause) else {
        return Err(invalid());
    };
    let unique = events::events_after(state, trigger.cause)
        .iter()
        .filter(|row| {
            row.cause == Some(trigger.cause)
                && matches!(&row.kind,
            EventKind::TriggerDiscovered { occurrence }
                if occurrence.source == Some(source)
                    && occurrence.controller == trigger.controller
                    && occurrence.ability == trigger.ability
                    && occurrence.context == trigger.context)
        })
        .count()
        == 1;
    let valid = unique
        && match trigger.context {
            TriggerContext::ActualStep {
                event,
                turn,
                source_owner,
            } => {
                event == trigger.cause
                    && source_owner == trigger.controller
                    && after > 0
                    && events::event_time(state, event).is_some_and(|time| {
                        time.turn_sequence == turn && time.active_player == Some(source_owner)
                    })
                    && matches!(events::event_at(state, event).map(|row| &row.kind),
                Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step: Step::Upkeep }))
                    if *active == source_owner)
            }
            TriggerContext::CounterRemoved { event, subject } => {
                event == trigger.cause
                    && subject == source
                    && before > 0
                    && after == 0
                    && matches!(events::event_at(state, event).map(|row| &row.kind),
                Some(EventKind::CounterRemoved { subject, counter, .. })
                    if *subject == source && counter == "time")
            }
            _ => false,
        };
    valid.then_some(()).ok_or_else(invalid)
}

pub fn resolve(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
) -> Result<Work, Error> {
    if !entry.object.targets.is_empty() || entry.instruction != 0 {
        return Err(invalid_state(
            "Suspend occurrence has an unrelated declaration",
        ));
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Suspend trigger lost its exiled source"))?;
    let actor = entry.object.controller;
    let current = host.has_live_suspended(state, actor, source);
    match entry.trigger_context {
        TriggerContext::ActualStep { .. } => {
            if current && state.counter_kind_count(source, CounterKind::Time)? > 0 {
                let cause = entry
                    .public_announcement
                    .ok_or_else(|| invalid_state("Suspend trigger has no public announcement"))?;
                host.place_time_counters(state, catalog, source, 1, true, cause, actor)?;
            }
            host.finish_resolution_flag(catalog, state, entry, true)
        }
        TriggerContext::CounterRemoved { .. } if !current => {
            host.finish_resolution_flag(catalog, state, entry, true)
        }
        TriggerContext::CounterRemoved { .. } => {
            let mut checked = entry.clone();
            checked.targets_checked = true;
            *state
                .scheduler
                .stack
                .last_mut()
                .ok_or_else(|| invalid_state("Suspend trigger disappeared"))? = checked.clone();
            let request = cast_request(host, state, catalog, &checked, actor)?;
            if child_cast::declare(host, state, catalog, &checked, request)?.is_none() {
                return host.finish_resolution_flag(catalog, state, &checked, true);
            }
            Ok(Work::Issue(
                actor,
                PendingKind::SuspendCast { parent: checked.id },
            ))
        }
        _ => Err(invalid_state("Suspend trigger has no lifecycle context")),
    }
}

pub fn valid_live_count(state: &State, source: ObjectRef) -> bool {
    time_count_at(state, source, events::tail(state))
        .is_some_and(|(_, count)| state.counter_kind_count(source, CounterKind::Time) == Ok(count))
}

pub const DECLINE_SLOT: &str = "suspend_decline";

fn cast_request(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
) -> Result<ChildRequest, Error> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("Suspend cast lost its source"))?;
    if !entry.targets_checked
        || entry.object.controller != actor
        || entry.instruction != 0
        || !host.has_live_suspended(state, actor, source)
        || !entry.public_announcement.is_some_and(|announcement| {
            valid_cast_parent(host, state, catalog, announcement, source, actor)
        })
    {
        return Err(invalid_state(
            "Suspend decision does not match its exact current resolving trigger",
        ));
    }
    Ok(ChildRequest {
        source,
        origin: Zone::Exile,
        limit: u32::MAX,
        authority: ChildAuthority::Suspend,
    })
}

fn pending_parent(state: &State, id: StackId) -> Result<&StackEntry, Error> {
    stack(state)
        .last()
        .filter(|entry| entry.id == id)
        .ok_or_else(|| invalid_state("Suspend decision lost its resolving stack item"))
}

pub fn decision_offers(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    let entry = pending_parent(state, parent)?;
    let request = cast_request(host, state, catalog, entry, actor)?;
    let child = child_cast::declare(host, state, catalog, entry, request)?
        .ok_or_else(|| invalid_state("Suspend cast is no longer offered"))?;
    if child.actor != actor {
        return Err(invalid_state("Suspend child choice changed its actor"));
    }
    let mut cast = child.offer;
    cast.id = OfferId(1);
    Ok(vec![
        Offer {
            id: OfferId(0),
            action: Action::Choose,
            choices: vec![ChoiceSlot {
                id: DECLINE_SLOT.into(),
                min: 1,
                max: 1,
                options: vec![ChoiceValue::Option {
                    id: "decline".into(),
                }],
            }],
        },
        cast,
    ])
}

pub fn payment_quote(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    actor: SeatId,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let entry = pending_parent(state, parent)?;
    let request = cast_request(host, state, catalog, entry, actor)?;
    child_cast::quote_declared(host, state, catalog, entry, request, prefix)
}

pub fn respond(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: StackId,
    offer: &Offer,
    selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    let entry = pending_parent(state, parent)?.clone();
    let request = cast_request(host, state, catalog, &entry, grant.actor())?;
    match &offer.action {
        Action::Choose if host.exact_option_id(selection, DECLINE_SLOT)? == "decline" => {}
        Action::Cast { source, .. } if *source == request.source => {
            child_cast::cast_declared(host, state, catalog, &entry, request, selection, grant)?;
            if !child_cast::accepted(state, &entry, grant) {
                return Err(invalid_state("Suspend cast lost its accepted decision"));
            }
        }
        _ => return Err(invalid_state("Suspend cast choice changed its authority")),
    }
    host.finish_resolution_flag(catalog, state, &entry, true)
}

/// Recheck the actual last-counter discovery behind a public parent announcement.
/// Used by the child-cast replay owner as well as the live resolution decision.
pub fn valid_cast_parent(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    source: ObjectRef,
    actor: SeatId,
) -> bool {
    let Some(row) = events::event_at(state, announcement) else {
        return false;
    };
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        controller,
        disclosure: Some(disclosure),
        stack,
    }) = &row.kind
    else {
        return false;
    };
    let Some(cause) = row.cause else { return false };
    if *controller != actor || disclosure.source != source {
        return false;
    }
    let mut matches = events::events_after(state, cause)
        .iter()
        .take_while(|event| event.id < announcement)
        .filter_map(|event| match &event.kind {
            EventKind::TriggerDiscovered { occurrence }
                if event.cause == Some(cause)
                    && occurrence.controller == actor
                    && occurrence.source == Some(source)
                    && occurrence.card == disclosure.program.card
                    && disclosure.program.ability.as_ref() == Some(&occurrence.ability)
                    && occurrence.context
                        == (TriggerContext::CounterRemoved {
                            event: cause,
                            subject: source,
                        }) =>
            {
                Some(occurrence)
            }
            _ => None,
        });
    let Some(occurrence) = matches.next() else {
        return false;
    };
    matches.next().is_none()
        && host.validate_trigger_receipt(state, catalog, occurrence).is_ok()
}
