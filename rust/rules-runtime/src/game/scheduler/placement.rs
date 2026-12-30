use super::execution::Work;
use super::stabilization::{finish_checks, require_cleanup_priority};
use super::types::{AfterChecks, PendingKind, PublicStackAnnouncement, StackDisclosureBasis};
use super::{
    IdenticalTriggerOrder, ProgramRef, SchedulerEvent, StackEntry, StackKind, StackObject, apnap_order, increment,
    invalid_state, live, stack,
};
use crate::game::actions;
use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, Catalog, Operation};
use crate::game::effects;
use crate::game::events::{
    self, EventKind, Trigger, TriggerContext, TriggerId, TriggerOrder, TriggerProgress,
    TriggerReceiptId,
};
use crate::game::state::{SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use std::collections::BTreeSet;

pub(super) fn place_waiting(
    catalog: &Catalog,
    state: &mut State,
    mut resume: AfterChecks,
    recheck: bool,
) -> Result<Work, Error> {
    let apnap = apnap_order(state);
    match events::next_triggers(state, &apnap)? {
        TriggerProgress::Ready(triggers) if triggers.is_empty() => {
            if recheck {
                Ok(Work::Check(resume))
            } else {
                finish_checks(state, resume)
            }
        }
        TriggerProgress::Ready(triggers) => {
            require_cleanup_priority(&mut resume);
            Ok(Work::PlaceBatch { triggers, resume })
        }
        TriggerProgress::Awaiting(request) => {
            require_cleanup_priority(&mut resume);
            if interchangeable(catalog, state, &request.triggers) {
                let refs = request
                    .triggers
                    .iter()
                    .map(|trigger| trigger.id)
                    .collect::<Vec<_>>();
                return order_batch(state, &request, &refs, resume);
            }
            Ok(Work::Issue(
                request.actor,
                PendingKind::TriggerOrder { request, resume },
            ))
        }
    }
}

pub(super) fn order_batch(
    state: &mut State,
    request: &TriggerOrder,
    order: &[TriggerId],
    mut resume: AfterChecks,
) -> Result<Work, Error> {
    let triggers = events::order_triggers(state, request, order)?;
    require_cleanup_priority(&mut resume);
    Ok(Work::PlaceBatch { triggers, resume })
}

pub(super) fn place_batch(
    catalog: &Catalog,
    state: &mut State,
    triggers: Vec<Trigger>,
    resume: AfterChecks,
) -> Result<Work, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("scheduler.trigger_placement");
    let mut waiting = triggers.into_iter();
    while let Some(trigger) = waiting.next() {
        match target_slots(catalog, state, &trigger)? {
            None => {
                events::emit_caused(
                    state,
                    trigger.cause,
                    events::EventKind::Scheduler(SchedulerEvent::TriggerUnavailable {
                        trigger: trigger.id,
                    }),
                )?;
            }
            Some(slots) if slots.is_empty() => place_trigger(catalog, state, trigger, None)?,
            Some(_) => {
                return Ok(Work::Issue(
                    trigger.controller,
                    PendingKind::TriggerTarget {
                        trigger: Box::new(trigger),
                        remaining: waiting.collect(),
                        resume,
                    },
                ));
            }
        }
    }
    Ok(Work::PlaceWaiting {
        resume,
        recheck: true,
    })
}

pub(super) fn resume_target(
    catalog: &Catalog,
    state: &mut State,
    trigger: Trigger,
    remaining: Vec<Trigger>,
    resume: AfterChecks,
    selection: &Selection,
) -> Result<Work, Error> {
    let ability = trigger_ability(catalog, &trigger)?;
    let declaration =
        actions::announced_trigger_declaration(state, catalog, &trigger, ability, selection)?;
    place_trigger(catalog, state, trigger, Some(declaration))?;
    Ok(Work::PlaceBatch {
        triggers: remaining,
        resume,
    })
}

pub(super) fn target_slots(
    catalog: &Catalog,
    state: &State,
    trigger: &Trigger,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let ability = trigger_ability(catalog, trigger)?;
    actions::trigger_target_slots(state, catalog, trigger, ability)
}

pub(super) fn trigger_ability<'a>(
    catalog: &'a Catalog,
    trigger: &Trigger,
) -> Result<&'a AbilityDefinition, Error> {
    catalog
        .card(&trigger.card)
        .and_then(|card| {
            card.abilities
                .iter()
                .find(|ability| ability.id == trigger.ability)
        })
        .filter(|ability| matches!(ability.kind, AbilityKind::Triggered { .. }))
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Waiting trigger lost its artifact ability",
            )
        })
}

fn interchangeable(catalog: &Catalog, state: &State, group: &[Trigger]) -> bool {
    let order = state.rules_profile().scheduler_modes().identical_trigger_order();
    if order == IdenticalTriggerOrder::AskController {
        return false;
    }
    let Some(first) = group.first() else {
        return false;
    };
    let Ok(ability) = trigger_ability(catalog, first) else {
        return false;
    };
    // Uniform results with no target or internal choice can be placed in the
    // causal source order when the same controller and source produce them.
    // A different occurrence binding remains significant if the rules read it.
    ability.targets.is_empty()
        && ability.modes.is_empty()
        && ability.target_groups.is_empty()
        && !ability.instructions.is_empty()
        && ability.instructions.iter().all(|operation| {
            matches!(
                operation,
                Operation::Draw { .. } | Operation::GainLife { .. }
            )
        })
        && group.iter().all(|next| {
            next.controller == first.controller
                && next.source == first.source
                && next.card == first.card
                && next.ability == first.ability
                && next.source_damage == first.source_damage
                && match order {
                    IdenticalTriggerOrder::NativeEstablished => {
                        !effects::uses_trigger_context(ability) || next.context == first.context
                    }
                    IdenticalTriggerOrder::ExactOccurrences
                    | IdenticalTriggerOrder::IgnoreUnusedDrawOrdinals => {
                        next.context == first.context && next.cause == first.cause
                    }
                    IdenticalTriggerOrder::AskController => false,
                }
        })
}

fn place_trigger(
    catalog: &Catalog,
    state: &mut State,
    trigger: Trigger,
    declaration: Option<actions::DeclaredTriggerTargets>,
) -> Result<(), Error> {
    let (targets, modes, groups) = declaration.map_or_else(
        || (Vec::new(), Vec::new(), Vec::new()),
        |value| (value.targets, value.modes, value.target_groups),
    );
    if catalog.schema_version() < 6 && (!modes.is_empty() || !groups.is_empty()) {
        return Err(invalid_state(
            "Earlier native format cannot declare factored triggers",
        ));
    }
    let object = StackObject {
        controller: trigger.controller,
        kind: StackKind::TriggeredAbility,
        source: trigger.source,
        program: ProgramRef {
            card: trigger.card,
            ability: Some(trigger.ability),
        },
        targets,
    };
    let receipt = TriggerReceiptId {
        id: trigger.id,
        cause: trigger.cause,
        discovery: trigger.discovery,
    };
    let stack = insert_stack(
        state,
        object,
        trigger.context,
        trigger.source_damage,
        Some(receipt),
        None,
    )?;
    if !modes.is_empty() || !groups.is_empty() {
        let entry = state
            .scheduler
            .stack
            .last_mut()
            .filter(|entry| entry.id == stack.0)
            .ok_or_else(|| invalid_state("Announced trigger lost its current stack item"))?;
        entry.triggered_modes = modes;
        entry.triggered_target_groups = groups;
        let event = SchedulerEvent::TriggerDeclared {
            stack: stack.0,
            controller: stack.1,
            occurrence: receipt,
            modes: entry.triggered_modes.clone(),
            target_groups: entry.triggered_target_groups.clone(),
            targets: entry.object.targets.clone(),
        };
        let declaration = events::emit_caused(state, receipt.cause, EventKind::Scheduler(event))?;
        state
            .scheduler
            .stack
            .last_mut()
            .filter(|entry| entry.id == stack.0)
            .ok_or_else(|| invalid_state("Trigger declaration lost its matching stack item"))?
            .trigger_declaration = Some(declaration);
    }
    report_stack_added(state, stack, Some(receipt.cause), None)
}

pub(super) fn validate_trigger_declaration(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
) -> Result<(), Error> {
    let Some(id) = entry.trigger_declaration else {
        if entry.triggered_modes.is_empty() && entry.triggered_target_groups.is_empty() {
            return Ok(());
        }
        return Err(invalid_state(
            "Saved trigger lost its original mode or target declaration",
        ));
    };
    let Some(occurrence) = entry.trigger_occurrence else {
        return Err(invalid_state("Trigger declaration lost its occurrence"));
    };
    let event = events::event_at(state, id);
    if catalog.schema_version() < 6
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.public_announcement.is_some_and(|added| id >= added)
        || !matches!(event, Some(row) if row.cause == Some(occurrence.cause) && matches!(&row.kind,
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, controller, occurrence: recorded, modes, target_groups, targets })
                if (*stack, *controller, *recorded) == (entry.id, entry.object.controller, occurrence)
                    && modes == &entry.triggered_modes && target_groups == &entry.triggered_target_groups
                    && targets == &entry.object.targets))
    {
        return Err(invalid_state(
            "Saved trigger declaration differs from its committed receipt",
        ));
    }
    Ok(())
}

pub(super) fn publish_action(
    catalog: &Catalog,
    state: &mut State,
    object: Option<StackObject>,
    action_events: Vec<events::EventKind>,
    paid_cost: Option<crate::game::actions::PaidCostReceipt>,
    note: Option<actions::StackNote>,
) -> Result<(), Error> {
    // The committed cast event observes its own real stack occurrence.
    // Preserve journal ordering: publish the cast before reporting the push.
    let stacked = object
        .map(|object| insert_stack(state, object, TriggerContext::None, None, None, paid_cost))
        .transpose()?;
    if note.is_some() && (stacked.is_none() || catalog.schema_version() < 6) {
        return Err(invalid_state("A stack note requires an admitted authored stack action"));
    }
    let mut announced = None;
    for event in action_events {
        let matches = stacked.is_some_and(|(id, _)| {
            stack(state)
                .last()
                .is_some_and(|entry| entry.id == id && action_matches(entry, &event))
        });
        let published = events::publish_action_event(state, catalog, event)?;
        if matches && announced.replace(published).is_some() {
            return Err(invalid_state(
                "Stacked action has duplicate announcement events",
            ));
        }
    }
    if let Some(stacked) = stacked {
        let item = state
            .scheduler
            .stack
            .last_mut()
            .ok_or_else(|| invalid_state("Action stack disappeared before announcement"))?;
        if item.id != stacked.0 || item.paid_cost.is_some() && announced.is_none() {
            return Err(invalid_state(
                "Paid stack action lacks its exact announcement",
            ));
        }
        item.action_announcement = announced;
        let public_activation = if item.object.kind == StackKind::ActivatedAbility {
            announced
        } else {
            None
        };
        if let Some(note) = note {
            let action = announced
                .filter(|_| note.author == stacked.1 && !note.text.trim().is_empty())
                .ok_or_else(|| invalid_state("Stack note changed its actual author or announcement"))?;
            let receipt = events::emit_caused(
                state,
                action,
                EventKind::Scheduler(SchedulerEvent::StackNoteAuthored { stack: stacked.0, note }),
            )?;
            state.scheduler.stack.last_mut()
                .ok_or_else(|| invalid_state("Authored note lost its stack entry"))?
                .note = Some(receipt);
        }
        report_stack_added(state, stacked, None, public_activation)?;
    }
    Ok(())
}

fn insert_stack(
    state: &mut State,
    object: StackObject,
    trigger_context: TriggerContext,
    trigger_source_damage: Option<events::DamageSource>,
    trigger_occurrence: Option<TriggerReceiptId>,
    paid_cost: Option<crate::game::actions::PaidCostReceipt>,
) -> Result<(StackId, SeatId), Error> {
    let controller = object.controller;
    let next = increment(state.scheduler.next_stack, "Stack IDs exhausted")?;
    state.scheduler.next_stack = next;
    let id = StackId(next);
    state.scheduler.stack.push(StackEntry {
        id,
        object,
        instruction: 0,
        targets_checked: false,
        trigger_context,
        trigger_source_damage,
        trigger_occurrence,
        public_announcement: None,
        paid_cost,
        action_announcement: None,
        note: None,
        previous_effect_result: None,
        triggered_modes: Vec::new(),
        triggered_target_groups: Vec::new(),
        trigger_declaration: None,
    });
    Ok((id, controller))
}

fn verified_stack_note<'a>(state: &'a State, entry: &StackEntry) -> Option<&'a actions::StackNote> {
    let event = events::event_at(state, entry.note?)?;
    let EventKind::Scheduler(SchedulerEvent::StackNoteAuthored { stack, note }) = &event.kind else {
        return None;
    };
    let announcement = events::event_at(state, entry.action_announcement?)?;
    let author = match announcement.kind {
        EventKind::SpellCast { seat, .. } | EventKind::AbilityActivated { seat, .. } => seat,
        _ => return None,
    };
    if *stack != entry.id
        || event.cause != Some(announcement.id)
        || note.author != author
        || note.text.trim().is_empty()
    {
        return None;
    }
    Some(note)
}

pub(super) fn validate_stack_note(catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return if entry.note.is_none() {
            Ok(())
        } else {
            Err(invalid_state("Established stack action retained an unadmitted note"))
        };
    }
    let mut authored = events::journal(state).iter().filter(|event| {
        matches!(event.kind, EventKind::Scheduler(SchedulerEvent::StackNoteAuthored { stack, .. }) if stack == entry.id)
    });
    if authored.next().map(|event| event.id) != entry.note
        || authored.next().is_some()
        || (entry.note.is_some() && verified_stack_note(state, entry).is_none())
    {
        return Err(invalid_state("Saved stack note differs from its exact authored occurrence"));
    }
    Ok(())
}

/// Read an active private note only for the original pilot who authored it.
pub fn stack_note<'a>(state: &'a State, entry: &StackEntry, author: SeatId) -> Option<&'a actions::StackNote> {
    let note = verified_stack_note(state, entry)?;
    (note.author == author && live(state, author) && stack(state).iter().any(|live| live == entry))
        .then_some(note)
}

fn report_stack_added(
    state: &mut State,
    (stack_id, controller): (StackId, SeatId),
    cause: Option<events::EventId>,
    public_activation: Option<events::EventId>,
) -> Result<(), Error> {
    let entry = stack(state)
        .last()
        .filter(|entry| entry.id == stack_id)
        .ok_or_else(|| invalid_state("Stack announcement lost its new entry"))?;
    let disclosure = entry.object.source.and_then(|source| {
        let basis = if let Some(event) = public_activation {
            StackDisclosureBasis::PublicActivation { event }
        } else {
            let card = state.object(source).ok()?;
            if card.face_down
                || card.phased_out
                || card.definition != entry.object.program.card
                || !matches!(
                    card.zone,
                    Zone::Battlefield | Zone::Stack | Zone::Graveyard | Zone::Exile | Zone::Command
                )
            {
                return None;
            }
            StackDisclosureBasis::PublicSource
        };
        Some(PublicStackAnnouncement {
            source,
            program: entry.object.program.clone(),
            basis,
        })
    });
    let public = disclosure.is_some();
    let event = events::EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: stack_id,
        controller,
        disclosure,
    });
    let announced = if let Some(cause) = cause {
        events::emit_caused(state, cause, event)
    } else {
        events::emit(state, event)
    }?;
    if public {
        state
            .scheduler
            .stack
            .last_mut()
            .ok_or_else(|| invalid_state("Stack announcement lost its entry"))?
            .public_announcement = Some(announced);
    }
    Ok(())
}

pub(super) fn action_matches(entry: &StackEntry, event: &events::EventKind) -> bool {
    if let events::EventKind::SpellCast {
        seat,
        source,
        ability,
        targets,
        ..
    } = event
    {
        entry.object.kind == StackKind::Spell
            && entry.object.controller == *seat
            && entry.object.source == Some(*source)
            && entry.object.program.ability.as_ref() == Some(ability)
            && entry.object.targets == *targets
    } else {
        activation_matches(entry, event)
    }
}
fn activation_matches(entry: &StackEntry, event: &events::EventKind) -> bool {
    let events::EventKind::AbilityActivated {
        seat,
        source,
        ability,
        targets,
        ..
    } = event
    else {
        return false;
    };
    entry.object.kind == StackKind::ActivatedAbility
        && entry.object.controller == *seat
        && entry.object.source == Some(*source)
        && entry.object.program.ability.as_ref() == Some(ability)
        && entry.object.targets == *targets
}

fn verified_public_announcement(state: &State, entry: &StackEntry) -> Option<()> {
    let at = entry.public_announcement?;
    let event = events::event_at(state, at)?;
    let events::EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure: Some(disclosure),
    }) = &event.kind
    else {
        return None;
    };
    if *stack != entry.id
        || *controller != entry.object.controller
        || Some(disclosure.source) != entry.object.source
        || disclosure.program != entry.object.program
        || event.cause != entry.trigger_occurrence.map(|receipt| receipt.cause)
    {
        return None;
    }
    if let StackDisclosureBasis::PublicActivation { event } = disclosure.basis {
        if event >= at || !activation_matches(entry, &events::event_at(state, event)?.kind) {
            return None;
        }
    }
    Some(())
}

pub(super) fn validate_public_announcement(state: &State, entry: &StackEntry) -> Result<(), Error> {
    if entry.public_announcement.is_some() && verified_public_announcement(state, entry).is_none() {
        return Err(invalid_state(
            "Saved public stack announcement differs from its stack entry",
        ));
    }
    Ok(())
}

/// Returns only the public printed definition captured at announcement.
/// The original source is never remapped to its current incarnation here.
pub(crate) fn public_stack_card<'a>(
    catalog: &'a Catalog,
    state: &State,
    entry: &StackEntry,
) -> Option<&'a CardDefinition> {
    verified_public_announcement(state, entry)?;
    catalog.card(&entry.object.program.card)
}
pub(super) fn validate_target_request(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    trigger: &Trigger,
    remaining: &[Trigger],
) -> Result<(), Error> {
    let mut ids = BTreeSet::new();
    if actor != trigger.controller
        || !target_slots(catalog, state, trigger)?.is_some_and(|slots| !slots.is_empty())
    {
        return Err(invalid_state("Saved trigger nomination changed"));
    }
    for trigger in std::iter::once(trigger).chain(remaining) {
        if trigger.controller != actor
            || !live(state, actor)
            || !ids.insert(trigger.id)
            || stack(state).iter().any(|entry| {
                entry
                    .trigger_occurrence
                    .is_some_and(|receipt| receipt.id == trigger.id)
            })
        {
            return Err(invalid_state(
                "Saved trigger batch contradicts placed triggers",
            ));
        }
        events::validate_trigger_receipt(state, catalog, trigger)?;
    }
    Ok(())
}

pub(super) fn validate_stack_receipt(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    if entry.object.kind != StackKind::TriggeredAbility {
        if entry.trigger_occurrence.is_some()
            || entry.trigger_source_damage.is_some()
            || !matches!(entry.trigger_context, TriggerContext::None)
        {
            return Err(invalid_state(
                "Nontrigger stack entry carries an occurrence",
            ));
        }
        return Ok(());
    }
    let Some(receipt) = entry.trigger_occurrence else {
        // M1.1 emitted only an untargeted self-entry trigger without these
        // receipts. Restrict the compatibility path to that exact shape.
        if catalog.schema_version() == 1
            && matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield
                }
            )
            && ability.targets.is_empty()
            && entry.trigger_source_damage.is_none()
            && matches!(entry.trigger_context, TriggerContext::None)
        {
            return Ok(());
        }
        return Err(invalid_state(
            "Triggered stack entry has no occurrence receipt",
        ));
    };
    let trigger = Trigger {
        id: receipt.id,
        cause: receipt.cause,
        discovery: receipt.discovery,
        source: entry.object.source,
        controller: entry.object.controller,
        card: entry.object.program.card.clone(),
        ability: ability.id.clone(),
        context: entry.trigger_context.clone(),
        source_damage: entry.trigger_source_damage.clone(),
    };
    events::validate_trigger_receipt(state, catalog, &trigger).map_err(Error::from)
}

fn trigger_order_for(state: &State, viewer: SeatId) -> Option<&TriggerOrder> {
    let pending = state
        .scheduler
        .pending
        .as_ref()
        .filter(|pending| pending.actor == viewer)?;
    match &pending.kind {
        PendingKind::TriggerOrder { request, .. }
            if request.actor == viewer && live(state, viewer) =>
        {
            Some(request)
        }
        _ => None,
    }
}

/// Private choice projection retains the authoritative options. The browser
/// still projects each object through its scoped presentation references.
pub(crate) fn trigger_order_previews(
    state: &State,
    viewer: SeatId,
) -> Vec<(ChoiceValue, crate::game::state::ObjectRef)> {
    trigger_order_for(state, viewer)
        .into_iter()
        .flat_map(|request| &request.triggers)
        .filter_map(|trigger| {
            trigger
                .source
                .map(|source| (super::choices::trigger_option(trigger.id), source))
        })
        .collect()
}

/// Recommend the existing order when equivalent damage is currently aimed at
/// the same declared recipient. A response can change individual relationships,
/// so this is never consumed by the scheduling path or used to merge triggers.
pub(crate) fn equivalent_trigger_order(
    catalog: &Catalog,
    state: &State,
    viewer: SeatId,
) -> Result<Option<Vec<ChoiceValue>>, Error> {
    let Some(request) = trigger_order_for(state, viewer) else {
        return Ok(None);
    };
    let [first, _, ..] = request.triggers.as_slice() else {
        return Ok(None);
    };
    let Some(source) = first.source else {
        return Ok(None);
    };
    let TriggerContext::Attack {
        declaration,
        recipient,
        ..
    } = first.context
    else {
        return Ok(None);
    };
    if !state
        .object(source)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.face_down && !card.phased_out)
    {
        return Ok(None);
    }
    let ability = trigger_ability(catalog, first)?;
    if !matches!(
        ability.kind,
        AbilityKind::Triggered {
            event: crate::game::artifacts::TriggerEvent::Attacked { .. },
        }
    ) || !ability.targets.is_empty()
        || !ability.modes.is_empty()
        || !ability.target_groups.is_empty()
        || !matches!(ability.instructions.as_slice(),
            [Operation::DamageTo { amount, recipient: crate::game::artifacts::RecipientRef::DeclaredAttack }] if *amount > 0)
    {
        return Ok(None);
    }
    let mut members = BTreeSet::new();
    for trigger in &request.triggers {
        let TriggerContext::Attack {
            declaration: other_declaration,
            recipient: other_recipient,
            member,
            ..
        } = trigger.context
        else {
            return Ok(None);
        };
        if trigger.source != Some(source)
            || trigger.controller != first.controller
            || trigger.card != first.card
            || trigger.ability != first.ability
            || trigger.source_damage != first.source_damage
            || other_declaration != declaration
            || other_recipient != recipient
            || !members.insert(member)
        {
            return Ok(None);
        }
        events::validate_trigger_receipt(state, catalog, trigger)?;
    }
    Ok(Some(
        request
            .triggers
            .iter()
            .map(|trigger| super::choices::trigger_option(trigger.id))
            .collect(),
    ))
}
