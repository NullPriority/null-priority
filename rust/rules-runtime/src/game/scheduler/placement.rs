use super::execution::Work;
use super::stabilization::{finish_checks, require_cleanup_priority};
use super::types::{AfterChecks, PendingKind, PublicStackAnnouncement, StackDisclosureBasis};
use super::{
    IdenticalTriggerOrder, ProgramRef, SchedulerEvent, StackEntry, StackKind, StackObject, apnap_order, increment,
    invalid_state, live, stack,
};
use crate::game::actions;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, Keyword, ManaCost, Operation,
};
use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
use crate::game::effects;
use crate::game::events::{
    self, EventKind, Trigger, TriggerContext, TriggerId, TriggerOrder, TriggerProgress,
    TriggerReceiptId,
};
use crate::game::state::{ObjectKind, SeatId, StackId, State, Zone};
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
    let declaration = if !trigger.reflexive_body.is_empty() {
        let (_, r_targets, r_groups) = effects::reflexive_trigger_parts(&trigger.reflexive_body);
        actions::announced_reflexive_trigger_declaration(
            state, catalog, &trigger, r_targets, r_groups, selection,
        )?
    } else {
        let ability = trigger_ability(catalog, &trigger)?;
        actions::announced_trigger_declaration(state, catalog, &trigger, ability, selection)?
    };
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
    if !trigger.reflexive_body.is_empty() {
        let (_, r_targets, r_groups) = effects::reflexive_trigger_parts(&trigger.reflexive_body);
        if r_targets.is_empty() && r_groups.is_empty() {
            return Ok(Some(Vec::new()));
        }
        return actions::reflexive_trigger_target_slots(
            state, catalog, trigger, r_targets, r_groups,
        );
    }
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
    let (targets, modes, groups, damage_shares) = declaration.map_or_else(
        || (Vec::new(), Vec::new(), Vec::new(), Vec::new()),
        |value| {
            (
                value.targets,
                value.modes,
                value.target_groups,
                value.damage_shares,
            )
        },
    );
    if catalog.schema_version() < 6
        && (!modes.is_empty() || !groups.is_empty() || !damage_shares.is_empty())
    {
        return Err(invalid_state(
            "Earlier native format cannot declare factored triggers",
        ));
    }
    let record_distinct_source = if !modes.is_empty() {
        let ability = trigger_ability(catalog, &trigger)?;
        if ability.distinct_trigger_modes_this_turn() {
            Some(trigger.source.ok_or_else(|| {
                invalid_state("Distinct-this-turn modal trigger lost its source object")
            })?)
        } else {
            None
        }
    } else {
        None
    };
    let reflexive_body = trigger.reflexive_body;
    let reflexive_paid_x = trigger.reflexive_paid_x;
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
    if !reflexive_body.is_empty() || reflexive_paid_x.is_some() {
        let entry = top_stack_mut(state, stack.0, "Reflexive trigger lost its current stack item")?;
        entry.reflexive_body = reflexive_body;
        entry.reflexive_paid_x = reflexive_paid_x;
    }
    if let Some(source) = record_distinct_source {
        let ability_id = top_stack_mut(state, stack.0, "Announced trigger lost its current stack item")?
            .object
            .program
            .ability
            .clone()
            .ok_or_else(|| {
                invalid_state("Distinct-this-turn modal trigger lost its ability id")
            })?;
        for &mode in &modes {
            state.record_distinct_trigger_mode(source, &ability_id, mode);
        }
    }
    if !modes.is_empty() || !groups.is_empty() || !damage_shares.is_empty()
        || (catalog.schema_version() >= 6
            && events::has_event_time(state)
            && super::stack(state).last().is_some_and(|item| !item.object.targets.is_empty()))
    {
        let entry = top_stack_mut(state, stack.0, "Announced trigger lost its current stack item")?;
        entry.triggered_modes = modes;
        entry.triggered_target_groups = groups;
        entry.triggered_damage_shares = damage_shares;
        let event = SchedulerEvent::TriggerDeclared {
            stack: stack.0,
            controller: stack.1,
            occurrence: receipt,
            modes: entry.triggered_modes.clone(),
            target_groups: entry.triggered_target_groups.clone(),
            targets: entry.object.targets.clone(),
            damage_shares: entry.triggered_damage_shares.clone(),
        };
        let declaration = events::emit_caused(state, receipt.cause, EventKind::Scheduler(event))?;
        top_stack_mut(state, stack.0, "Trigger declaration lost its matching stack item")?
            .trigger_declaration = Some(declaration);
    }
    report_stack_added(catalog, state, stack, Some(receipt.cause), None)
}

pub(super) fn validate_trigger_declaration(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
) -> Result<(), Error> {
    let Some(id) = entry.trigger_declaration else {
        if entry.triggered_modes.is_empty()
            && entry.triggered_target_groups.is_empty()
            && entry.triggered_damage_shares.is_empty()
        {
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
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, controller, occurrence: recorded, modes, target_groups, targets, damage_shares })
                if (*stack, *controller, *recorded) == (entry.id, entry.object.controller, occurrence)
                    && modes == &entry.triggered_modes && target_groups == &entry.triggered_target_groups
                    && targets == &entry.object.targets && damage_shares == &entry.triggered_damage_shares))
    {
        return Err(invalid_state(
            "Saved trigger declaration differs from its committed receipt",
        ));
    }
    Ok(())
}

/// In-flight receipt for the one ordinary cast transaction. It cannot be
/// restored or sent to a pilot, and owns no independent gameplay state.
pub(crate) struct ProvisionalCast {
    id: StackId,
    placement: events::EventId,
    revision: u64,
    object: StackObject,
    declaration: CostDeclaration,
    default_destination: Zone,
}

impl ProvisionalCast {
    pub(crate) fn id(&self) -> StackId {
        self.id
    }

    pub(crate) fn placement_event(&self) -> events::EventId {
        self.placement
    }
}

pub(crate) fn begin_cast_placement(
    state: &mut State,
    object: StackObject,
    declaration: &CostDeclaration,
    default_destination: Zone,
    arrival: events::EventId,
) -> Result<ProvisionalCast, Error> {
    let controller = object.controller;
    let source = object.source.ok_or_else(|| invalid_state("A placed spell requires its exact physical card"))?;
    let card = state.object(source)?;
    if !actions::uses_native_prepayment_placement(state)
        || object.kind != StackKind::Spell
        || !live(state, controller)
        || super::turn(state).priority != Some(controller)
        || state.scheduler.pending.is_some()
        || card.zone != Zone::Stack
        || card.controller != controller
        || card.definition != object.program.card
        || object.program.ability.is_none()
        || stack(state).iter().any(|entry| entry.object.source == Some(source)
            && entry.object.kind == StackKind::Spell)
        || !matches!(default_destination, Zone::Battlefield | Zone::Graveyard | Zone::Exile)
        || !matches!(events::event_at(state, arrival).map(|event| &event.kind),
            Some(EventKind::ZoneChanged { to: Some(placed), destination: Zone::Stack, .. })
                if *placed == source)
        || !events::event_time(state, arrival).is_some_and(|time| time.revision == state.revision())
    {
        return Err(invalid_state("Cast placement differs from the actual authorized physical spell"));
    }
    let (id, _) = insert_stack(
        state, object.clone(), TriggerContext::None, None, None, None,
    )?;
    let placement = events::emit_caused(
        state,
        arrival,
        EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack: id, actor: controller, source }),
    )?;
    Ok(ProvisionalCast {
        id,
        placement,
        revision: state.revision(),
        object,
        declaration: declaration.clone(),
        default_destination,
    })
}

fn finish_cast_placement(
    state: &mut State,
    token: ProvisionalCast,
    paid: PaidCostReceipt,
) -> Result<(StackId, SeatId), Error> {
    let current_revision = state.revision();
    let placed = events::event_at(state, token.placement)
        .ok_or_else(|| invalid_state("Prepayment placement lost its committed receipt"))?;
    if !matches!(placed.kind, EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack, actor, source })
        if stack == token.id && actor == token.object.controller && Some(source) == token.object.source)
    {
        return Err(invalid_state("Prepayment placement changed its actual source receipt"));
    }
    let entry = state.scheduler.stack.last_mut()
        .filter(|entry| entry.id == token.id && entry.object == token.object)
        .ok_or_else(|| invalid_state("The prepayment spell is no longer the original top stack item"))?;
    let source = entry.object.source
        .ok_or_else(|| invalid_state("Prepayment placement lost its physical source"))?;
    if current_revision != token.revision
        || entry.action_announcement.is_some()
        || entry.public_announcement.is_some()
        || entry.paid_cost.is_some()
        || entry.targets_checked
        || entry.instruction != 0
        || paid.payer != entry.object.controller
        || entry.object.program.ability.as_ref() != Some(&paid.ability)
        || paid.announced_source.id != source.id
        || paid.announced_source.incarnation.checked_add(1) != Some(source.incarnation)
        || paid.declaration != token.declaration
        || paid.default_destination != Some(token.default_destination)
    {
        return Err(invalid_state("Payment changed the prepayment stack placement"));
    }
    let actual = (entry.id, entry.object.controller);
    entry.paid_cost = Some(paid);
    Ok(actual)
}

pub(super) fn publish_action(
    catalog: &Catalog,
    state: &mut State,
    object: Option<StackObject>,
    action_events: Vec<events::EventKind>,
    paid_cost: Option<crate::game::actions::PaidCostReceipt>,
    note: Option<actions::StackNote>,
    provisional: Option<ProvisionalCast>,
) -> Result<(), Error> {
    // The committed cast event observes its own real stack occurrence.
    // Preserve journal ordering: publish the cast before reporting the push.
    let placed_before_payment = provisional.is_some();
    let stacked = match (object, provisional, paid_cost) {
        (None, Some(token), Some(paid)) => Some(finish_cast_placement(state, token, paid)?),
        (Some(object), None, _) if actions::uses_native_prepayment_placement(state) && object.kind == StackKind::Spell => {
            return Err(invalid_state("A current cast must already have placed its physical spell"));
        }
        (object, None, paid) => object
            .map(|object| insert_stack(state, object, TriggerContext::None, None, None, paid))
            .transpose()?,
        _ => return Err(invalid_state("A cast must finish its one existing stack entry after payment")),
    };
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
        let item = top_stack_mut(state, stacked.0, "Action stack disappeared before announcement")?;
        if item.paid_cost.is_some() && announced.is_none() {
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
            top_stack_mut(state, stacked.0, "Authored note lost its stack entry")?
                .note = Some(receipt);
        }
        let cause = if placed_before_payment { announced } else { None };
        report_stack_added(catalog, state, stacked, cause, public_activation)?;
        place_storm_copies(catalog, state, stacked.0)?;
        place_conspire_copies(catalog, state, stacked.0)?;
        place_replicate_copies(catalog, state, stacked.0)?;
        place_casualty_copies(catalog, state, stacked.0)?;
    }
    Ok(())
}

/// CR 702.78: Place one real `ObjectKind::Copy` stack spell copy per paid
/// Conspire instance on the original cast. Copies carry `paid_cost: None`,
/// `action_announcement: None`, and `is_copy: true`, so Conspire can never
/// re-trigger recursively on its own copy.
fn place_conspire_copies(
    catalog: &Catalog,
    state: &mut State,
    original_id: StackId,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let (controller, copy_count) = {
        let Some(entry) = stack(state).last().filter(|entry| entry.id == original_id) else {
            return Ok(());
        };
        if entry.object.kind != StackKind::Spell || entry.is_copy {
            return Ok(());
        }
        let Some(paid) = entry.paid_cost.as_ref() else {
            return Ok(());
        };
        if paid.declaration.conspire_paid.is_empty() {
            return Ok(());
        }
        let ability_id = entry
            .object
            .program
            .ability
            .as_deref()
            .ok_or_else(|| invalid_state("Conspire spell has no executable ability"))?;
        let ability = catalog
            .card(&entry.object.program.card)
            .and_then(|card| card.abilities.iter().find(|ab| ab.id == ability_id))
            .ok_or_else(|| invalid_state("Conspire spell lost its artifact ability"))?;
        let cost = ability
            .costs
            .as_ref()
            .ok_or_else(|| invalid_state("Conspire payment lacks an authored CostSpec"))?;
        for payment in &paid.declaration.conspire_paid {
            if !cost
                .conspire
                .iter()
                .any(|spec| spec.instance_id == payment.instance_id)
            {
                return Err(invalid_state(
                    "Conspire payment names an unauthored instance_id",
                ));
            }
        }
        (entry.object.controller, paid.declaration.conspire_paid.len())
    };
    for _ in 0..copy_count {
        let _ = copy_stack_item(catalog, state, original_id, controller, None)?;
    }
    Ok(())
}

/// CR 702.56: Place K real `ObjectKind::Copy` stack spell copies where K is the
/// committed repetition count for the authored Replicate `RepeatableAddon` slot.
/// Copies carry `paid_cost: None`, `action_announcement: None`, and `is_copy: true`,
/// so Replicate can never re-trigger recursively on its own copies.
fn place_replicate_copies(
    catalog: &Catalog,
    state: &mut State,
    original_id: StackId,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let (controller, copy_count) = {
        let Some(entry) = stack(state).last().filter(|entry| entry.id == original_id) else {
            return Ok(());
        };
        if entry.object.kind != StackKind::Spell || entry.is_copy {
            return Ok(());
        }
        let Some(paid) = entry.paid_cost.as_ref() else {
            return Ok(());
        };
        let Some(ability_id) = entry.object.program.ability.as_deref() else {
            return Ok(());
        };
        let Some(cost) = catalog
            .card(&entry.object.program.card)
            .and_then(|card| card.abilities.iter().find(|ab| ab.id == ability_id))
            .and_then(|ability| ability.costs.as_ref())
        else {
            return Ok(());
        };
        let Some(replicate) = cost.replicate.as_ref() else {
            return Ok(());
        };
        if !cost
            .addons
            .iter()
            .any(|addon| addon.slot == replicate.slot)
        {
            return Err(invalid_state(
                "Replicate cost slot does not reference an authored RepeatableAddon",
            ));
        }
        let count = paid.declaration.repetitions(replicate.slot).unwrap_or(0);
        if count == 0 {
            return Ok(());
        }
        (entry.object.controller, count)
    };
    for _ in 0..copy_count {
        let _ = copy_stack_item(catalog, state, original_id, controller, None)?;
    }
    Ok(())
}

/// CR 702.153: Place one real `ObjectKind::Copy` stack spell copy per paid
/// Casualty instance on the original cast. Copies carry `paid_cost: None`,
/// `action_announcement: None`, and `is_copy: true`, so Casualty can never
/// re-trigger recursively on its own copy.
fn place_casualty_copies(
    catalog: &Catalog,
    state: &mut State,
    original_id: StackId,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let (controller, copy_count) = {
        let Some(entry) = stack(state).last().filter(|entry| entry.id == original_id) else {
            return Ok(());
        };
        if entry.object.kind != StackKind::Spell || entry.is_copy {
            return Ok(());
        }
        let Some(paid) = entry.paid_cost.as_ref() else {
            return Ok(());
        };
        if paid.declaration.casualty_paid.is_empty() {
            return Ok(());
        }
        let ability_id = entry
            .object
            .program
            .ability
            .as_deref()
            .ok_or_else(|| invalid_state("Casualty spell has no executable ability"))?;
        let ability = catalog
            .card(&entry.object.program.card)
            .and_then(|card| card.abilities.iter().find(|ab| ab.id == ability_id))
            .ok_or_else(|| invalid_state("Casualty spell lost its artifact ability"))?;
        let cost = ability
            .costs
            .as_ref()
            .ok_or_else(|| invalid_state("Casualty payment lacks an authored CostSpec"))?;
        for payment in &paid.declaration.casualty_paid {
            if !cost
                .casualty
                .iter()
                .any(|spec| spec.instance_id == payment.instance_id)
            {
                return Err(invalid_state(
                    "Casualty payment names an unauthored instance_id",
                ));
            }
        }
        (entry.object.controller, paid.declaration.casualty_paid.len())
    };
    for _ in 0..copy_count {
        let _ = copy_stack_item(catalog, state, original_id, controller, None)?;
    }
    Ok(())
}

/// CR 702.40: Place real `ObjectKind::Copy` stack spell copies for each
/// Storm instance and earlier committed `SpellCast` this turn. Copies carry
/// `action_announcement: None` so they never increment storm count or trigger
/// Storm recursively, and inherit the original spell's `program` and `targets`.
fn place_storm_copies(
    catalog: &Catalog,
    state: &mut State,
    original_id: StackId,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 {
        return Ok(());
    }
    let (hooks, controller, source, program, targets) = {
        let Some(entry) = stack(state).last().filter(|entry| entry.id == original_id) else {
            return Ok(());
        };
        let hooks = pending_stack_placement_hooks(catalog, state, entry);
        if entry.object.kind != StackKind::Spell
            || hooks.storm_instances == 0
            || hooks.storm_copies_per_trigger == 0
        {
            return Ok(());
        }
        let Some(source) = entry.object.source else {
            return Ok(());
        };
        (
            hooks,
            entry.object.controller,
            source,
            entry.object.program.clone(),
            entry.object.targets.clone(),
        )
    };
    let total_copies = hooks
        .storm_instances
        .saturating_mul(hooks.storm_copies_per_trigger);
    if total_copies == 0 {
        return Ok(());
    }
    let eligible = state
        .object(source)
        .is_ok_and(|card| !card.face_down && card.zone != Zone::Outside)
        && catalog.card(&program.card).is_some_and(|card| !card.token);
    if !eligible {
        return Ok(());
    }
    for _ in 0..total_copies {
        let copy_ref = state.create_copy_of_object(
            catalog,
            controller,
            controller,
            source,
            Zone::Stack,
            false,
            None,
        )?;
        let copy_object = StackObject {
            controller,
            kind: StackKind::Spell,
            source: Some(copy_ref),
            program: program.clone(),
            targets: targets.clone(),
        };
        let copy_stack =
            insert_stack(state, copy_object, TriggerContext::None, None, None, None)?;
        if let Some(entry) = state.scheduler.stack.last_mut().filter(|e| e.id == copy_stack.0) {
            entry.is_copy = true;
        }
        // Copies are not cast (`action_announcement: None`), so
        // `verified_public_announcement` requires `event.cause == None`.
        report_stack_added(catalog, state, copy_stack, None, None)?;
    }
    Ok(())
}

/// CR 707.10: Copy a spell or ability currently on the stack.
///
/// Spells create a real `ObjectKind::Copy` object in `Zone::Stack` via
/// `state.create_copy_of_object`; activated and triggered abilities keep the
/// original entry's `source`. Both copy `triggered_modes` and
/// `triggered_target_groups`, mark `is_copy = true`, and omit cast/trigger
/// receipts (`action_announcement`, `paid_cost`, `trigger_occurrence`, etc.).
pub(crate) fn copy_stack_item(
    catalog: &Catalog,
    state: &mut State,
    original_id: StackId,
    controller: SeatId,
    override_targets: Option<Vec<Target>>,
) -> Result<Option<StackId>, Error> {
    let (
        kind,
        orig_source,
        program,
        orig_targets,
        triggered_modes,
        triggered_target_groups,
        triggered_damage_shares,
    ) = {
        let Some(entry) = stack(state).iter().find(|entry| entry.id == original_id) else {
            return Ok(None);
        };
        (
            entry.object.kind,
            entry.object.source,
            entry.object.program.clone(),
            entry.object.targets.clone(),
            entry.triggered_modes.clone(),
            entry.triggered_target_groups.clone(),
            entry.triggered_damage_shares.clone(),
        )
    };
    if !live(state, controller) {
        return Ok(None);
    }
    let copy_source = match kind {
        StackKind::Spell => {
            let Some(source) = orig_source else {
                return Ok(None);
            };
            let eligible = state
                .object(source)
                .is_ok_and(|card| !card.face_down && card.zone != Zone::Outside)
                && catalog.card(&program.card).is_some_and(|card| !card.token);
            if !eligible {
                return Ok(None);
            }
            Some(state.create_copy_of_object(
                catalog,
                controller,
                controller,
                source,
                Zone::Stack,
                false,
                None,
            )?)
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => orig_source,
    };
    let copy_object = StackObject {
        controller,
        kind,
        source: copy_source,
        program,
        targets: override_targets.unwrap_or(orig_targets),
    };
    let copy_stack =
        insert_stack(state, copy_object, TriggerContext::None, None, None, None)?;
    {
        let entry = top_stack_mut(state, copy_stack.0, "Copied stack item lost its entry")?;
        entry.triggered_modes = triggered_modes;
        entry.triggered_target_groups = triggered_target_groups;
        entry.triggered_damage_shares = triggered_damage_shares;
        entry.is_copy = true;
    }
    if kind == StackKind::TriggeredAbility && catalog.schema_version() >= 6
        && events::has_event_time(state)
    {
        let targets = stack(state).last().ok_or_else(|| invalid_state("Missing trigger copy"))?
            .object.targets.clone();
        if !targets.is_empty() {
            let original = events::journal(state).iter().rev().find(|row| matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == original_id
            )).ok_or_else(|| invalid_state("Missing copied trigger placement"))?.id;
            events::emit_caused(state, original, EventKind::Scheduler(
                SchedulerEvent::TriggerCopyDeclared {
                    stack: copy_stack.0, original: original_id, controller, targets,
                },
            ))?;
        }
    }
    // Copies are not cast or triggered (`action_announcement: None`,
    // `trigger_occurrence: None`), so `report_stack_added` emits with
    // `cause: None` and `public_activation: None`.
    report_stack_added(catalog, state, copy_stack, None, None)?;
    Ok(Some(copy_stack.0))
}

pub(super) fn validate_cast_placement(catalog: &Catalog, state: &State, entry: &StackEntry) -> Result<(), Error> {
    let mut placements = events::journal(state).iter().filter(|event| matches!(
        event.kind, EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack, .. }) if stack == entry.id
    ));
    let receipt = placements.next();
    let is_copy_spell = entry.object.kind == StackKind::Spell
        && entry.object.source.is_some_and(|source| {
            state
                .object(source)
                .is_ok_and(|card| card.kind == ObjectKind::Copy)
        });
    if catalog.schema_version() < 6
        || !actions::uses_native_prepayment_placement(state)
        || entry.object.kind != StackKind::Spell
    {
        return if receipt.is_none() { Ok(()) } else {
            Err(invalid_state("A noncurrent spell carried an unadmitted placement receipt"))
        };
    }
    if is_copy_spell {
        return if receipt.is_none()
            && entry.action_announcement.is_none()
            && entry.paid_cost.is_none()
        {
            Ok(())
        } else {
            Err(invalid_state("A copied stack spell carried a cast receipt"))
        };
    }
    let source = entry.object.source.ok_or_else(|| invalid_state("Placed spell has no physical object"))?;
    let announced = entry.action_announcement
        .ok_or_else(|| invalid_state("Placed spell has no actual cast announcement"))?;
    let receipt = receipt
        .ok_or_else(|| invalid_state("Current spell is missing its prepayment placement receipt"))?;
    if placements.next().is_some()
        || !matches!(receipt.kind, EventKind::Scheduler(SchedulerEvent::SpellPlaced { stack, actor, source: placed })
            if (stack, actor, placed) == (entry.id, entry.object.controller, source))
        || receipt.id >= announced
        || !receipt.cause.is_some_and(|arrival| arrival < receipt.id && matches!(
            events::event_at(state, arrival).map(|event| &event.kind),
            Some(EventKind::ZoneChanged { to: Some(placed), destination: Zone::Stack, .. }) if *placed == source
        ))
    {
        return Err(invalid_state("Saved cast placement differs from its real prepayment move"));
    }
    Ok(())
}

fn top_stack_mut<'a>(
    state: &'a mut State,
    expected: StackId,
    missing: &str,
) -> Result<&'a mut StackEntry, Error> {
    state
        .scheduler
        .stack
        .last_mut()
        .filter(|entry| entry.id == expected)
        .ok_or_else(|| invalid_state(missing))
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
        counter_target_snapshot: None,
        ward_payment: None,
        triggered_target_groups: Vec::new(),
        triggered_damage_shares: Vec::new(),
        trigger_declaration: None,
        is_copy: false,
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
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
    catalog: &Catalog,
    state: &mut State,
    (stack_id, controller): (StackId, SeatId),
    cause: Option<events::EventId>,
    public_activation: Option<events::EventId>,
) -> Result<(), Error> {
    let entry = stack(state)
        .last()
        .filter(|entry| entry.id == stack_id)
        .ok_or_else(|| invalid_state("Stack announcement lost its new entry"))?;
    let check_crime = catalog.schema_version() >= 6
        && events::has_event_time(state)
        && !entry.object.targets.is_empty()
        && (!entry.is_copy || entry.object.kind == StackKind::TriggeredAbility);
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
        top_stack_mut(state, stack_id, "Stack announcement lost its entry")?
            .public_announcement = Some(announced);
    }
    // Only a completed placement can publish a crime into the waiting APNAP batch.
    if check_crime {
        events::occurrences::publish_committed_crime(state, catalog, announced)?;
    }
    Ok(())
}

/// CR 115.7. Preserve the original announcement, including any cast-time
/// payment and crime history. Each change is a later stack mutation.
pub(crate) fn change_spell_target(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, original: StackId,
    previous: Target, replacement: Target,
) -> Result<(), Error> {
    let actor = entry.object.controller;
    let announcement = entry.public_announcement
        .ok_or_else(|| invalid_state("Target change lacks its resolving announcement"))?;
    let spell = stack(state).iter().find(|item| item.id == original)
        .ok_or_else(|| invalid_state("Targeted spell disappeared"))?;
    if stack(state).last() != Some(entry) || !entry.targets_checked
        || original == entry.id || !live(state, actor)
        || entry.object.targets != [Target::Stack { stack: original }]
        || spell.object.kind != StackKind::Spell || spell.targets_checked
        || spell.object.targets != [previous] || previous == replacement
        || !entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| matches!(ability.instructions.as_slice(), [payment] if payment.is_retarget_payment()) || matches!(ability.instructions.as_slice(),
                [Operation::ChangeSingleSpellTarget] | [Operation::ChangeSingleSpellTarget, Operation::LoseLifeForTargetSpellManaValue]))
        || !effects::legal_single_change(state, catalog, spell, &replacement)?
    {
        return Err(invalid_state("Invalid mandatory spell target change"));
    }
    validate_public_announcement(state, entry)?;
    let index = stack(state).iter().position(|item| item.id == original)
        .ok_or_else(|| invalid_state("Targeted spell is no longer active"))?;
    events::emit_caused(state, announcement, EventKind::Scheduler(SchedulerEvent::SpellTargetChanged {
        actor, resolver: entry.id, stack: original, previous, replacement,
    }))?;
    state.scheduler.stack[index].object.targets[0] = replacement;
    Ok(())
}

fn changed_target(previous: Target, replacement: Target, current: Target) -> Option<Target> {
    (previous == current && previous != replacement).then_some(replacement)
}

/// The immutable SpellCast row remains authoritative for the initial target.
/// Reconstruct the live target through causally bound, distinct resolver events.
pub(super) fn restored_action_matches(
    catalog: &Catalog, state: &State, entry: &StackEntry, event: &EventKind,
) -> bool {
    let EventKind::SpellCast { targets, .. } = event else { return action_matches(entry, event) };
    let mut initial = entry.clone();
    initial.object.targets.clone_from(targets);
    if !action_matches(&initial, event) { return false; }
    let mut resolvers = BTreeSet::new();
    for row in events::journal(state) {
        let EventKind::Scheduler(SchedulerEvent::SpellTargetChanged {
            stack, actor, resolver, previous, replacement,
        }) = &row.kind else { continue };
        if *stack != entry.id { continue; }
        let Some(parent) = row.cause.and_then(|id| events::event_at(state, id)) else { return false };
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: added, controller, disclosure: Some(disclosure),
        }) = &parent.kind else { return false };
        if *resolver == entry.id || added != resolver || actor != controller
            || !resolvers.insert(*resolver) || parent.id >= row.id
            || entry.action_announcement.is_none_or(|id| id >= parent.id)
            || !disclosure.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .is_some_and(|ability| matches!(ability.instructions.as_slice(), [payment] if payment.is_retarget_payment()) || matches!(ability.instructions.as_slice(),
                    [Operation::ChangeSingleSpellTarget] | [Operation::ChangeSingleSpellTarget, Operation::LoseLifeForTargetSpellManaValue]))
            || matches!(replacement, Target::Stack { stack } if *stack == entry.id)
        {
            return false;
        }
        let payment = disclosure.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| matches!(ability.instructions.as_slice(),
                [op] if op.is_retarget_payment()));
        if payment && !events::journal(state).iter().any(|decline| {
            decline.cause == Some(parent.id) && decline.id < row.id
                && matches!(decline.kind, EventKind::Scheduler(SchedulerEvent::RetargetPaymentDeclined {
                    payer, resolver: by, stack: changed,
                }) if payer == entry.object.controller && by == *resolver && changed == entry.id)
        }) { return false; }
        let [current] = initial.object.targets.as_mut_slice() else { return false; };
        let Some(next) = changed_target(*previous, *replacement, *current) else { return false; };
        *current = next;
    }
    initial.object.targets == entry.object.targets
}

#[test]
fn changed_target_chain_rejects_noops_and_reordered_replay() {
    let a = Target::Player { seat: SeatId(0) };
    let b = Target::Player { seat: SeatId(1) };
    let c = Target::Player { seat: SeatId(2) };
    assert_eq!(changed_target(a, a, a), None);
    assert_eq!(changed_target(b, c, a), None);
    assert_eq!(changed_target(b, c, changed_target(a, b, a).unwrap()), Some(c));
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
    let expected_cause = if let Some(receipt) = entry.trigger_occurrence {
        Some(receipt.cause)
    } else if entry.object.kind == StackKind::Spell
        && actions::uses_native_prepayment_placement(state)
    {
        entry.action_announcement
    } else {
        None
    };
    if *stack != entry.id
        || *controller != entry.object.controller
        || Some(disclosure.source) != entry.object.source
        || disclosure.program != entry.object.program
        || event.cause != expected_cause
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
            || !entry.triggered_damage_shares.is_empty()
        {
            return Err(invalid_state(
                "Nontrigger stack entry carries an occurrence",
            ));
        }
        return Ok(());
    }
    let Some(receipt) = entry.trigger_occurrence else {
        // CR 707.10: Copied triggered abilities are placed on the stack
        // without a fresh trigger occurrence receipt.
        if entry.is_copy
            && entry.action_announcement.is_none()
            && entry.paid_cost.is_none()
            && entry.trigger_source_damage.is_none()
            && matches!(entry.trigger_context, TriggerContext::None)
        {
            return Ok(());
        }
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
        reflexive_body: Vec::new(),
        reflexive_paid_x: None,
        granted: false,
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
    let Ok(ability) = trigger_ability(catalog, first) else {
        return Ok(None);
    };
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

/// Deterministic stack-placement trigger metadata derived from the committed
/// `SpellCast` announcement and printed card definition (never card names).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct StackPlacementHooks {
    /// Number of separate `Keyword::Storm` instances on the spell (CR 702.40b).
    pub storm_instances: usize,
    /// Number of other spells cast earlier during the same turn (CR 702.40a).
    pub storm_copies_per_trigger: usize,
    /// Number of separate `Keyword::Cascade` instances on the spell (CR 702.85b).
    pub cascade_instances: usize,
    /// Exclusive mana-value ceiling for each Cascade trigger (CR 702.85a).
    pub cascade_mana_value: Option<u32>,
    /// True when the spell has `Keyword::Rebound` and was cast from hand (CR 702.88a).
    pub rebound_on_resolution: bool,
}

impl StackPlacementHooks {
    pub(crate) const fn has_any(&self) -> bool {
        self.storm_instances > 0 || self.cascade_instances > 0 || self.rebound_on_resolution
    }
}

/// CR 702.40a: Count committed `SpellCast` events in `turn_sequence` strictly
/// before `before`.
pub(crate) fn storm_count_for_turn(
    state: &State,
    turn_sequence: u64,
    before: events::EventId,
) -> usize {
    events::journal(state)
        .iter()
        .take_while(|event| event.id < before)
        .filter(|event| {
            matches!(event.kind, EventKind::SpellCast { .. })
                && events::event_time(state, event.id)
                    .is_some_and(|time| time.turn_sequence == turn_sequence)
        })
        .count()
}

fn printed_mana_value(cost: ManaCost, announced_x: Option<u32>) -> u32 {
    let base = u32::from(cost.generic)
        .saturating_add(cost.colored.iter().copied().map(u32::from).sum::<u32>());
    base.saturating_add(announced_x.unwrap_or(0))
}

/// CR 702.85a: True when `card` is a nonland card whose mana value is strictly
/// less than `max_exclusive_mv`.
pub(crate) fn cascade_card_is_eligible(card: &CardDefinition, max_exclusive_mv: u32) -> bool {
    !card.has_type(CardType::Land)
        && card
            .mana_cost
            .is_some_and(|cost| printed_mana_value(cost, None) < max_exclusive_mv)
}

/// Compute Storm (CR 702.40), Cascade (CR 702.85), and Rebound (CR 702.88)
/// hooks for an already-announced spell on the stack.
pub(crate) fn pending_stack_placement_hooks(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
) -> StackPlacementHooks {
    if entry.object.kind != StackKind::Spell {
        return StackPlacementHooks {
            storm_instances: 0,
            storm_copies_per_trigger: 0,
            cascade_instances: 0,
            cascade_mana_value: None,
            rebound_on_resolution: false,
        };
    }
    let Some(card) = catalog.card(&entry.object.program.card) else {
        return StackPlacementHooks {
            storm_instances: 0,
            storm_copies_per_trigger: 0,
            cascade_instances: 0,
            cascade_mana_value: None,
            rebound_on_resolution: false,
        };
    };
    let storm_instances = card
        .keywords
        .iter()
        .filter(|keyword| **keyword == Keyword::Storm)
        .count();
    let cascade_instances = card
        .keywords
        .iter()
        .filter(|keyword| **keyword == Keyword::Cascade)
        .count();
    let has_rebound = card.keywords.contains(&Keyword::Rebound);
    let announcement = entry
        .action_announcement
        .and_then(|id| events::event_at(state, id));
    let (storm_copies_per_trigger, announced_x, cast_from_hand) = match announcement {
        Some(event) => match event.kind {
            EventKind::SpellCast {
                announced_x,
                origin,
                ..
            } => {
                let copies = if storm_instances > 0 {
                    events::event_time(state, event.id)
                        .map(|time| storm_count_for_turn(state, time.turn_sequence, event.id))
                        .unwrap_or(0)
                } else {
                    0
                };
                (copies, announced_x, origin == Zone::Hand)
            }
            _ => (0, None, false),
        },
        None => (0, None, false),
    };
    let cascade_mana_value = if cascade_instances > 0 {
        card.mana_cost
            .map(|cost| printed_mana_value(cost, announced_x))
    } else {
        None
    };
    StackPlacementHooks {
        storm_instances,
        storm_copies_per_trigger,
        cascade_instances,
        cascade_mana_value,
        rebound_on_resolution: has_rebound && cast_from_hand,
    }
}

/// Outcome of executing one Cascade trigger (CR 702.85a).
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CascadeResolution {
    /// Exiled cards that were not cast and were placed on the bottom of the
    /// controller's library in a random order.
    pub bottomed: Vec<crate::game::state::ObjectRef>,
    /// First exiled nonland card with mana value strictly less than the
    /// trigger's ceiling, if any. It remains in `Zone::Exile` so the caller can
    /// offer a free cast without paying its mana cost.
    pub hit: Option<crate::game::state::ObjectRef>,
}

/// CR 702.85a: Exile cards from the top of `controller`'s library one at a time
/// until a nonland card with mana value strictly less than `max_exclusive_mv`
/// is exiled (or the library is empty). All other exiled cards are placed on
/// the bottom of `controller`'s library in a deterministic random order via
/// `state.random_below`.
///
/// The hit card (if any) stays in `Zone::Exile` for the caller's free-cast
/// offer. If the controller declines or cannot legally cast it, pass it to
/// [`bottom_cascade_exiled_cards`].
#[allow(dead_code)]
pub(crate) fn execute_cascade_exile(
    catalog: &Catalog,
    state: &mut State,
    controller: SeatId,
    max_exclusive_mv: u32,
) -> Result<CascadeResolution, Error> {
    let mut missed = Vec::new();
    let mut hit = None;
    let library = state.library_objects(controller)?;
    for top in library {
        let Some(card_def) = state
            .object(top)
            .ok()
            .and_then(|card| catalog.card(&card.definition))
        else {
            break;
        };
        let eligible = cascade_card_is_eligible(card_def, max_exclusive_mv);
        let arrival = events::move_zone(
            state,
            catalog,
            events::ZoneProposal::for_object(state, top, Zone::Exile, None)?,
        )?;
        if eligible {
            hit = Some(arrival.object);
            break;
        }
        missed.push(arrival.object);
    }
    let bottomed = bottom_cascade_exiled_cards(catalog, state, controller, &missed)?;
    Ok(CascadeResolution { bottomed, hit })
}

/// CR 702.85a: Return exiled Cascade cards to the bottom of `owner`'s library
/// in a deterministic random order using `state.random_below`.
#[allow(dead_code)]
pub(crate) fn bottom_cascade_exiled_cards(
    catalog: &Catalog,
    state: &mut State,
    owner: SeatId,
    exiled: &[crate::game::state::ObjectRef],
) -> Result<Vec<crate::game::state::ObjectRef>, Error> {
    if exiled.is_empty() {
        return Ok(Vec::new());
    }
    let mut moved = Vec::with_capacity(exiled.len());
    for &obj in exiled {
        let arrival = events::move_zone(
            state,
            catalog,
            events::ZoneProposal::for_object(state, obj, Zone::Library, Some(owner))?,
        )?;
        moved.push(arrival.object);
    }
    // `move_zone` pushes each card onto the top of the library, so the
    // resulting top-first window is `moved` reversed.
    let mut original_top = moved.clone();
    original_top.reverse();
    let mut bottom_order = moved;
    for index in (1..bottom_order.len()).rev() {
        let swap = state.random_below(Some("cascade-bottom"), (index + 1) as u64)? as usize;
        bottom_order.swap(index, swap);
    }
    state.finish_scry(owner, original_top.len(), &original_top, &[], &bottom_order)?;
    Ok(bottom_order)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
        ActivationTiming, CardProvenance, ManaColor, ManaOutput, fixture_ability,
    };

    fn test_card(
        id: &str,
        card_types: Vec<CardType>,
        mana_cost: Option<ManaCost>,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_land = card_types.contains(&CardType::Land);
        let (colors, abilities) = if is_land {
            (
                vec![],
                vec![fixture_ability(
                    format!("{id}:mana"),
                    AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([
                                0, 0, 0, 1, 0, 0,
                            ])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    vec![],
                    vec![],
                )],
            )
        } else {
            (
                vec![ManaColor::Red],
                vec![fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![crate::game::artifacts::Operation::Draw { amount: 1 }],
                )],
            )
        };
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Hook Test".into(),
            card_types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords,
            colors,
            color_identity: vec![ManaColor::Red],
            mana_cost,
            aura_enchant: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn cascade_eligibility_excludes_lands_and_equal_or_higher_mana_values() {
        let land = test_card("land", vec![CardType::Land], None, vec![]);
        let cheap = test_card(
            "cheap",
            vec![CardType::Instant],
            Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            vec![],
        );
        let equal = test_card(
            "equal",
            vec![CardType::Sorcery],
            Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            vec![],
        );
        assert!(!cascade_card_is_eligible(&land, 3));
        assert!(cascade_card_is_eligible(&cheap, 3));
        assert!(!cascade_card_is_eligible(&equal, 3));
        assert_eq!(
            printed_mana_value(
                ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                Some(2),
            ),
            4
        );
    }

    #[test]
    fn execute_cascade_exile_hits_first_eligible_and_bottoms_misses() {
        use crate::game::artifacts::fixture_catalog_with_tokens;
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let keeper_id = "20000000-0000-0000-0000-000000000010";
        let cheap_id = "20000000-0000-0000-0000-000000000011";
        let land_id = "20000000-0000-0000-0000-000000000012";
        let equal_id = "20000000-0000-0000-0000-000000000013";
        let catalog = fixture_catalog_with_tokens(
            vec![
                test_card(
                    keeper_id,
                    vec![CardType::Instant],
                    Some(ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 1, 0, 0],
                    }),
                    vec![],
                ),
                test_card(
                    cheap_id,
                    vec![CardType::Instant],
                    Some(ManaCost {
                        generic: 1,
                        colored: [0, 0, 0, 1, 0, 0],
                    }),
                    vec![],
                ),
                test_card(land_id, vec![CardType::Land], None, vec![]),
                test_card(
                    equal_id,
                    vec![CardType::Sorcery],
                    Some(ManaCost {
                        generic: 2,
                        colored: [0, 0, 0, 1, 0, 0],
                    }),
                    vec![],
                ),
            ],
            vec![],
        )
        .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let lib_card = |id: &str| FixtureCard {
            definition: id.into(),
            owner: a,
            controller: a,
            zone: Zone::Library,
            tapped: false,
            commander: false,
        };
        // Bottom -> top: keeper, cheap (MV 2), land, equal (MV 3).
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "cascade-exile".into(),
                seed: 7,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    lib_card(keeper_id),
                    lib_card(cheap_id),
                    lib_card(land_id),
                    lib_card(equal_id),
                ],
            },
        )
        .unwrap();
        let _ = b;

        let outcome = execute_cascade_exile(&catalog, &mut state, a, 3).unwrap();
        let hit = outcome.hit.expect("expected eligible card");
        assert_eq!(state.object(hit).unwrap().zone, Zone::Exile);
        assert_eq!(state.object(hit).unwrap().definition.as_str(), cheap_id);
        assert_eq!(outcome.bottomed.len(), 2);

        let library_after = state.library_objects(a).unwrap();
        assert_eq!(library_after.len(), 3);
        assert_eq!(
            state.object(library_after[0]).unwrap().definition.as_str(),
            keeper_id
        );
        let mut bottom_defs = vec![
            state.object(library_after[1]).unwrap().definition.as_str(),
            state.object(library_after[2]).unwrap().definition.as_str(),
        ];
        bottom_defs.sort();
        assert_eq!(bottom_defs, vec![land_id, equal_id]);
    }

    #[test]
    fn place_conspire_copies_creates_one_non_recursive_copy_per_paid_instance() {
        use crate::game::artifacts::cost::{ConspireCostSpec, ConspirePayment, CostSpec};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef};

        let spell_id = "00000000-0000-0000-0000-000000000401";
        let conspire_spec = CostSpec {
            conspire: vec![ConspireCostSpec {
                instance_id: "front:conspire:1".into(),
            }],
            ..CostSpec::default()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Conspire Copy Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![crate::game::artifacts::ManaColor::Red],
            color_identity: vec![crate::game::artifacts::ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: Some(conspire_spec),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "3".repeat(64),
                rulings_source_hash: "3".repeat(64),
                card_program_fingerprint: "3".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "conspire-copy-test".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: spell_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_card = state.card(state.objects_in(SeatId(0), Zone::Hand)[0]).unwrap().reference();
        let stack_card = state
            .move_object(hand_card, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let fake_cre = |id: u64| ObjectRef {
            id: crate::game::state::ObjectId(id),
            incarnation: 1,
        };
        let make_receipt = |paid: Vec<ConspirePayment>| PaidCostReceipt {
            payer: SeatId(0),
            announced_source: ObjectRef {
                id: stack_card.id,
                incarnation: stack_card.incarnation - 1,
            },
            ability: format!("{spell_id}:spell"),
            declaration: CostDeclaration {
                conspire_paid: paid,
                ..CostDeclaration::default()
            },
            mana_spent: [1, 0, 0, 1, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };

        // Unpaid spell produces zero copies.
        let (unpaid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(Vec::new())),
        )
        .unwrap();
        place_conspire_copies(&catalog, &mut state, unpaid_id).unwrap();
        assert_eq!(stack(&state).len(), 1);

        // Paid spell produces exactly one copy with `is_copy: true` and `paid_cost: None`.
        let (paid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [fake_cre(10), fake_cre(11)],
            }])),
        )
        .unwrap();
        place_conspire_copies(&catalog, &mut state, paid_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
        let copy = stack(&state).last().unwrap();
        assert!(copy.is_copy);
        assert!(copy.paid_cost.is_none());
        assert!(copy.action_announcement.is_none());

        // Calling place_conspire_copies on the copy itself creates zero additional copies.
        let copy_id = copy.id;
        place_conspire_copies(&catalog, &mut state, copy_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
    }

    #[test]
    fn place_replicate_copies_handles_zero_one_two_and_prevents_recursion() {
        use crate::game::artifacts::cost::{
            CostSlotId, CostSpec, DeclaredAddon, RepeatableAddon, ReplicateCostSpec,
        };
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef};

        let spell_id = "00000000-0000-0000-0000-000000000402";
        let replicate_spec = CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
            }],
            replicate: Some(ReplicateCostSpec {
                instance_id: "front:replicate:line:1".into(),
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Replicate Copy Fixture".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![crate::game::artifacts::ManaColor::Blue],
            color_identity: vec![crate::game::artifacts::ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: Some(replicate_spec),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "4".repeat(64),
                rulings_source_hash: "4".repeat(64),
                card_program_fingerprint: "4".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "replicate-copy-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: spell_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_card = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_card = state
            .move_object(hand_card, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let make_receipt = |repetitions: u32| PaidCostReceipt {
            payer: SeatId(0),
            announced_source: ObjectRef {
                id: stack_card.id,
                incarnation: stack_card.incarnation - 1,
            },
            ability: format!("{spell_id}:spell"),
            declaration: CostDeclaration {
                addons: vec![DeclaredAddon {
                    slot: CostSlotId(0),
                    repetitions,
                }],
                ..CostDeclaration::default()
            },
            mana_spent: [0, 2 + repetitions, 0, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        let push_spell = |state: &mut State, repetitions: u32| {
            let (id, _) = insert_stack(
                state,
                StackObject {
                    controller: SeatId(0),
                    kind: StackKind::Spell,
                    source: Some(stack_card),
                    program: ProgramRef {
                        card: spell_id.into(),
                        ability: Some(format!("{spell_id}:spell")),
                    },
                    targets: Vec::new(),
                },
                TriggerContext::None,
                None,
                None,
                Some(make_receipt(repetitions)),
            )
            .unwrap();
            id
        };

        // K = 0: zero copies placed.
        let id_0 = push_spell(&mut state, 0);
        place_replicate_copies(&catalog, &mut state, id_0).unwrap();
        assert_eq!(stack(&state).len(), 1);

        // K = 1: one real copy placed with `is_copy: true` and `paid_cost: None`.
        let id_1 = push_spell(&mut state, 1);
        place_replicate_copies(&catalog, &mut state, id_1).unwrap();
        assert_eq!(stack(&state).len(), 3);
        let copy_1 = stack(&state).last().unwrap();
        assert!(copy_1.is_copy);
        assert!(copy_1.paid_cost.is_none());
        assert!(copy_1.action_announcement.is_none());

        // K = 2: two real copies placed; copies themselves never recurse.
        let id_2 = push_spell(&mut state, 2);
        place_replicate_copies(&catalog, &mut state, id_2).unwrap();
        assert_eq!(stack(&state).len(), 6);
        let copy_2a_id = stack(&state)[4].id;
        let copy_2b = &stack(&state)[5];
        assert!(stack(&state)[4].is_copy && stack(&state)[4].paid_cost.is_none());
        assert!(copy_2b.is_copy && copy_2b.paid_cost.is_none());
        place_replicate_copies(&catalog, &mut state, copy_2a_id).unwrap();
        assert_eq!(stack(&state).len(), 6);
    }

    #[test]
    fn place_casualty_copies_creates_one_non_recursive_copy_per_paid_instance() {
        use crate::game::artifacts::cost::{CasualtyCostSpec, CasualtyPayment, CostSpec};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef};

        let spell_id = "00000000-0000-0000-0000-000000000402";
        let casualty_spec = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 1,
            }],
            ..CostSpec::default()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Casualty Copy Fixture".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![crate::game::artifacts::ManaColor::Blue],
            color_identity: vec![crate::game::artifacts::ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: Some(casualty_spec),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "4".repeat(64),
                rulings_source_hash: "4".repeat(64),
                card_program_fingerprint: "4".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell_def]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "casualty-copy-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: spell_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_card = state
            .card(state.objects_in(SeatId(0), Zone::Hand)[0])
            .unwrap()
            .reference();
        let stack_card = state
            .move_object(hand_card, Zone::Stack, Some(SeatId(0)))
            .unwrap();
        let fake_cre = ObjectRef {
            id: crate::game::state::ObjectId(20),
            incarnation: 1,
        };
        let make_receipt = |paid: Vec<CasualtyPayment>| PaidCostReceipt {
            payer: SeatId(0),
            announced_source: ObjectRef {
                id: stack_card.id,
                incarnation: stack_card.incarnation - 1,
            },
            ability: format!("{spell_id}:spell"),
            declaration: CostDeclaration {
                casualty_paid: paid,
                ..CostDeclaration::default()
            },
            mana_spent: [1, 1, 0, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };

        // Declined casualty produces zero copies.
        let (unpaid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(Vec::new())),
        )
        .unwrap();
        place_casualty_copies(&catalog, &mut state, unpaid_id).unwrap();
        assert_eq!(stack(&state).len(), 1);

        // Paid casualty produces exactly one copy with `is_copy: true` and `paid_cost: None`.
        let (paid_id, _) = insert_stack(
            &mut state,
            StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: Some(stack_card),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            TriggerContext::None,
            None,
            None,
            Some(make_receipt(vec![CasualtyPayment {
                instance_id: "front:casualty:line:1".into(),
                creature: fake_cre,
            }])),
        )
        .unwrap();
        place_casualty_copies(&catalog, &mut state, paid_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
        let copy = stack(&state).last().unwrap();
        assert!(copy.is_copy);
        assert!(copy.paid_cost.is_none());
        assert!(copy.action_announcement.is_none());

        // Calling place_casualty_copies on the copy itself creates zero additional copies.
        let copy_id = copy.id;
        place_casualty_copies(&catalog, &mut state, copy_id).unwrap();
        assert_eq!(stack(&state).len(), 3);
    }
}
