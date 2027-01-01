use super::execution::Work;
use super::stabilization::{finish_checks, require_cleanup_priority};
use super::types::{AfterChecks, PendingKind, PublicStackAnnouncement, StackDisclosureBasis};
use super::{
    IdenticalTriggerOrder, ProgramRef, SchedulerEvent, StackEntry, StackKind, StackObject, apnap_order, increment,
    invalid_state, live, stack,
};
use crate::game::actions;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, Keyword, Operation,
};
#[cfg(test)]
use crate::game::artifacts::ManaCost;
use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
use crate::game::artifacts::instruction_path::visit_instruction_paths;
use crate::game::effects;
use crate::game::events::{
    self, EventKind, Trigger, TriggerContext, TriggerId, TriggerOrder, TriggerProgress,
    TriggerReceiptId, ZoneArrival,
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
    if matches!(trigger.context, TriggerContext::Ward { .. }) {
        return Ok(Some(Vec::new()));
    }
    if !trigger.reflexive_body.is_empty() {
        let (_, r_targets, r_groups) = effects::reflexive_trigger_parts(&trigger.reflexive_body);
        if r_targets.is_empty() && r_groups.is_empty() {
            return Ok(Some(Vec::new()));
        }
        return actions::reflexive_trigger_target_slots(
            state, catalog, trigger, r_targets, r_groups,
        );
    }
    if super::cascade::is_trigger(trigger) || events::player_speed::is_inherent_trigger(trigger) {
        events::validate_trigger_receipt(state, catalog, trigger)?;
        return Ok(Some(Vec::new()));
    }
    let ability = trigger_ability(catalog, trigger)?;
    if super::suspend::is_permission(ability) || super::miracle::is_permission(ability) {
        events::validate_trigger_receipt(state, catalog, trigger)?;
        return Ok(Some(Vec::new()));
    }
    actions::trigger_target_slots(state, catalog, trigger, ability)
}

pub(super) fn trigger_ability<'a>(
    catalog: &'a Catalog,
    trigger: &Trigger,
) -> Result<&'a AbilityDefinition, Error> {
    catalog
        .card(&trigger.card)
        .and_then(|card| {
            card.all_face_abilities()
                .find(|ability| ability.id == trigger.ability)
        })
        .or_else(|| catalog.reanimation_companion(&trigger.card, &trigger.ability))
        .filter(|ability| matches!(ability.kind, AbilityKind::Triggered { .. })
            || super::suspend::is_permission(ability) || super::miracle::is_permission(ability))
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
    let ward_payment = if matches!(trigger.context, TriggerContext::Ward { .. }) {
        events::validate_trigger_receipt(state, catalog, &trigger)?;
        Some(events::occurrences::ward_receipt(state, &trigger)
            .ok_or_else(|| invalid_state("Ward placement lost its original payment"))?)
    } else {
        None
    };
    let transform_guard = trigger_transform_body(catalog, &trigger.ability, &trigger.reflexive_body)?;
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
    if let Some(cost) = ward_payment {
        let entry = top_stack_mut(state, stack.0, "Ward trigger lost its placement")?;
        entry.ward_payment = Some(cost);
    }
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
    // Preserve the identity of every original room trigger, even if it
    // has no modes or targets. A copied ability has no fresh occurrence.
    let current = super::stack(state).last().ok_or_else(|| invalid_state("Missing trigger stack item"))?;
    let room = matches!(events::event_at(state, receipt.cause).map(|row| &row.kind),
        Some(EventKind::DungeonEntered { .. }))
        || events::initiative::is_program(catalog, &current.object.program.card,
            current.object.program.ability.as_deref())
        || events::initiative::is_authored_take(catalog, current.object.program.ability.as_deref());
    let copy_occurrence = current.object.program.ability.as_deref()
        .and_then(|id| catalog.ability(id)).is_some_and(uses_copy_occurrence);
    if room || transform_guard || copy_occurrence || super::top_library_cast::is_ripple(catalog, current)
        || matches!(state.scheduler.stack.last().map(|entry| &entry.trigger_context), Some(TriggerContext::Cascade { .. } | TriggerContext::Cipher { .. })) || !modes.is_empty() || !groups.is_empty() || !damage_shares.is_empty()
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
    report_stack_added(catalog, state, stack, Some(receipt.cause), None, None)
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
            && (entry.is_copy || !super::top_library_cast::is_ripple(catalog, entry))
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
                    && restored_target_matches(catalog, state, entry, targets)
                    && damage_shares == &entry.triggered_damage_shares))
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
    child: Option<&super::child_cast::ChildQuote>,
) -> Result<ProvisionalCast, Error> {
    let controller = object.controller;
    let source = object.source.ok_or_else(|| invalid_state("A placed spell requires its exact physical card"))?;
    let card = state.object(source)?;
    if !actions::uses_native_prepayment_placement(state)
        || object.kind != StackKind::Spell
        || !live(state, controller)
        || match child {
            None => super::turn(state).priority != Some(controller),
            Some(quote) => !quote.permits_placement(state, &object, declaration),
        }
        || state.scheduler.pending.is_some()
        || card.zone != Zone::Stack
        || card.controller != controller
        || card.definition != object.program.card
        || object.program.ability.is_none()
        || stack(state).iter().any(|entry| entry.object.source == Some(source)
            && entry.object.kind == StackKind::Spell)
        || !matches!(default_destination, Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Hand)
        || !cast_arrival_matches(state, arrival, &object)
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
    let prepared_carrier = placed.cause.and_then(|id| events::event_at(state, id))
        .and_then(|row| match &row.kind {
            EventKind::Scheduler(SchedulerEvent::PreparedCopyMade { carrier, .. })
                if cast_arrival_matches(state, row.id, &token.object) => Some(*carrier),
            _ => None,
        });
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
        || !prepared_carrier.map_or_else(|| paid.announced_source.id == source.id
                && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation),
            |carrier| paid.announced_source == carrier)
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
    wards: Vec<actions::PreparedWard>,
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
        let was_awakened = item.paid_cost.as_ref().is_some_and(|paid|
            paid.declaration.cast_method == crate::game::artifacts::CastMethod::Awaken);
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
        let item = top_stack_mut(state, stacked.0, "Stack action lost its announced choices")?;
        if catalog.schema_version() >= 6 && item.object.kind == StackKind::Spell
            && let Some(paid) = &item.paid_cost
            && let declaration = super::copied_choices::Choices::from_paid(catalog, paid)
            && declaration != super::copied_choices::Choices::default()
        {
            let cast = announced.ok_or_else(|| invalid_state("spell choices lack their cast"))?;
            events::emit_caused(state, cast, EventKind::Scheduler(
                SchedulerEvent::OriginalSpellChoices { stack: stacked.0, declaration },
            ))?;
        }
        let cause = if placed_before_payment || was_awakened
            || super::copied_choices::has_original_choices(state, stacked.0) { announced } else { None };
        report_stack_added(catalog, state, stacked, cause, public_activation, Some(wards))?;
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
        report_stack_added(catalog, state, copy_stack, None, None, None)?;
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
        ward_payment,
        trigger_context,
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
            entry.ward_payment,
            entry.trigger_context,
        )
    };
    if ward_payment.is_some() && override_targets.as_ref().is_some_and(|targets| !targets.is_empty()) {
        return Err(invalid_state("Ward specifies no targets to replace"));
    }
    if !live(state, controller) {
        return Ok(None);
    }
    let inherited = stack(state).iter().find(|original| original.id == original_id)
        .map(|original| super::copied_choices::choices_to_copy(catalog, state, original, controller, override_targets.as_deref()))
        .transpose()?.flatten();
    let grouped_exile = kind == StackKind::Spell
        && program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| ability.instructions == [Operation::ExileAnnouncedSpells]);
    let (grouped_exile_origin, triggered_target_groups) = if grouped_exile {
        let original = stack(state).iter().find(|item| item.id == original_id)
            .ok_or_else(|| invalid_state("grouped stack exile lost its original"))?;
        validate_public_announcement(catalog, state, original)?;
        let groups = original.paid_cost.as_ref().map_or(
            triggered_target_groups.as_slice(), |paid| paid.declaration.target_groups.as_slice(),
        );
        crate::game::actions::bound_group(
            groups, &orig_targets, crate::game::artifacts::action_targets::TargetGroupId(0),
        )?;
        if let Some(new) = &override_targets {
            let mut unique = BTreeSet::new();
            if new.len() != orig_targets.len()
                || new.iter().any(|target| !matches!(target, Target::Stack { stack } if unique.insert(*stack)))
            {
                return Err(Error::new(ErrorCode::InvalidSelection,
                    "stack exile copy needs one distinct spell for each original target"));
            }
        }
        let origin = original.public_announcement
            .ok_or_else(|| invalid_state("stack exile copy lacks its original announcement"))?;
        (Some(origin), groups.to_vec())
    } else {
        (None, triggered_target_groups)
    };
    let awaken_origin = if kind == StackKind::Spell
        && program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|body| matches!(body.kind, AbilityKind::AwakenedSpell { .. }))
    {
        let original = stack(state).iter().find(|entry| entry.id == original_id)
            .ok_or_else(|| invalid_state("Awaken copy lost its original spell"))?;
        let recorded = original.public_announcement.ok_or_else(||
            invalid_state("Awaken copy lost its original stack announcement"))?;
        validate_public_announcement(catalog, state, original)?;
        if !original.is_copy
            && !original.paid_cost.as_ref().is_some_and(|paid| {
                paid.declaration.cast_method == crate::game::artifacts::CastMethod::Awaken
                    && original.action_announcement.and_then(|id| events::event_at(state, id))
                        .is_some_and(|row| restored_action_matches(catalog, state, original, &row.kind))
            })
        {
            return Err(invalid_state("Awaken copy requires the committed alternate cast"));
        }
        Some(recorded)
    } else {
        None
    };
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
            let bestowed = state.object(source)?.is_bestowed();
            let copy = state.create_copy_of_object(
                catalog, controller, controller, source, Zone::Stack, false, None,
            )?;
            if bestowed {
                state.install_bestowed_form(catalog, copy)?;
            }
            Some(copy)
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => orig_source,
    };
    let transform_guard = kind == StackKind::TriggeredAbility
        && program.ability.as_deref().map(|id| trigger_transform_body(catalog, id, &[])).transpose()?.unwrap_or(false);
    let copy_occurrence = kind == StackKind::TriggeredAbility
        && program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(uses_copy_occurrence);
    let bound_power_cost = kind == StackKind::TriggeredAbility && program.ability.as_deref()
        .and_then(|id| catalog.ability(id)).is_some_and(is_power_cost_modifier);
    if bound_power_cost && override_targets.as_ref().is_some_and(|targets| !targets.is_empty()) {
        return Err(invalid_state("bound power cost trigger has no targets to replace"));
    }
    if super::cascade::is_program(&program) {
        return Err(Error::unsupported("cascade.copy", "copy trigger",
            "copying Cascade needs the copier's distinct resolving authority"));
    }
    if program.ability.as_deref().and_then(|id| catalog.ability(id)).is_some_and(|ability|
        matches!(ability.kind, AbilityKind::Triggered {
            event: crate::game::artifacts::TriggerEvent::EncodedCombatDamage,
        }))
    {
        return Err(Error::unsupported("cipher.copy_trigger", "copy trigger",
            "Cipher trigger copies require distinct resolving authority"));
    }
    let inherent_speed = events::player_speed::is_inherent_program(&program);
    let initiative = events::initiative::is_program(catalog, &program.card, program.ability.as_deref())
        || events::initiative::is_authored_take(catalog, program.ability.as_deref());
    if inherent_speed && override_targets.as_ref().is_some_and(|targets| !targets.is_empty()) {
        return Err(invalid_state("inherent speed trigger has no targets"));
    }
    let equipment_activation = if kind == StackKind::ActivatedAbility
        && program.ability.as_deref().and_then(|id| catalog.ability(id)).is_some_and(|ability|
            matches!(ability.instructions.as_slice(), [
                crate::game::artifacts::Operation::PhaseOutEquippedCreature,
            ]))
    {
        let original = stack(state).iter().find(|entry| entry.id == original_id)
            .ok_or_else(|| invalid_state("equipped phasing copy lost its original stack item"))?;
        Some(events::occurrences::equipped_phasing_activation(state, original)
            .ok_or_else(|| invalid_state("equipped phasing copy lacks its activation snapshot"))?.0.id)
    } else {
        None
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
        if let Some((_, choices)) = &inherited {
            entry.triggered_modes.clone_from(&choices.modes);
            entry.triggered_target_groups.clone_from(&choices.groups);
            entry.triggered_damage_shares.clone_from(&choices.shares);
        } else {
            entry.triggered_modes = triggered_modes;
            entry.triggered_target_groups = triggered_target_groups;
            entry.triggered_damage_shares = triggered_damage_shares;
        }
        if let Some(cost) = ward_payment {
            entry.ward_payment = Some(cost);
            entry.trigger_context = trigger_context;
        }
        if bound_power_cost {
            entry.trigger_context = trigger_context;
        }
        entry.is_copy = true;
    }
    if kind == StackKind::TriggeredAbility && catalog.schema_version() >= 6
        && (transform_guard || copy_occurrence || events::has_event_time(state))
    {
        let targets = stack(state).last().ok_or_else(|| invalid_state("Missing trigger copy"))?
            .object.targets.clone();
        let throne = stack(state).last().is_some_and(|entry| {
            catalog.dungeon_room(crate::game::effects::throne::ROOM)
                .is_some_and(|(card, ability)| entry.object.program.card == card.id
                    && entry.object.program.ability.as_ref() == Some(&ability.id))
        });
        let phase_hold = stack(state).last().and_then(|entry| {
            entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        }).is_some_and(|ability| matches!(ability.instructions.as_slice(), [
            crate::game::artifacts::Operation::UntapAndHoldCreaturesWithTimeCounters,
        ]));
        let sealed_copy = stack(state).last().is_some_and(|entry|
            super::runestone::is_room(catalog, entry)
                || effects::venture_wizard::is_room(catalog, entry)
                || super::top_library_cast::is_ripple(catalog, entry));
        if transform_guard || !targets.is_empty() || ward_payment.is_some() || inherent_speed
            || initiative || throne || sealed_copy || bound_power_cost || phase_hold || copy_occurrence
        {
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
    effects::temporary_activation::publish_copy(catalog, state, original_id, copy_stack.0)?;
    // The copy is not itself a paid activation. A copied Equipment ability
    // retains the original activation only for its attachment-information operand.
    if let Some(origin) = awaken_origin {
        let targets = stack(state).last().ok_or_else(|| invalid_state("Awaken copy lost its stack placement"))?
            .object.targets.clone();
        events::emit_caused(state, origin, EventKind::Scheduler(SchedulerEvent::AwakenCopyDeclared {
            stack: copy_stack.0, controller, targets,
        }))?;
    }
    if let Some(origin) = grouped_exile_origin {
        let targets = stack(state).last().ok_or_else(|| invalid_state("stack exile copy lost placement"))?
            .object.targets.clone();
        events::emit_caused(state, origin, EventKind::Scheduler(SchedulerEvent::StackExileCopyDeclared {
            stack: copy_stack.0, controller, targets,
        }))?;
    }
    let choice_origin = if let Some((origin, declaration)) = inherited {
        let targets = stack(state).last().ok_or_else(|| invalid_state("spell copy lost stack choices"))?
            .object.targets.clone();
        events::emit_caused(state, origin, EventKind::Scheduler(SchedulerEvent::CopiedSpellChoices {
            stack: copy_stack.0, controller, targets, declaration,
        }))?;
        Some(origin)
    } else { None };
    report_stack_added(catalog, state, copy_stack,
        equipment_activation.or(awaken_origin).or(grouped_exile_origin).or(choice_origin), None, None)?;
    Ok(Some(copy_stack.0))
}

/// A copy created by an instruction waits above the other stack objects while
/// its resolving parent finishes. The parent stays the scheduler's active frame.
pub(crate) fn copy_stack_item_during_resolution(
    catalog: &Catalog,
    state: &mut State,
    parent: &StackEntry,
    original: StackId,
    targets: Option<Vec<Target>>,
) -> Result<Option<StackId>, Error> {
    let parent_index = stack(state).len().checked_sub(1)
        .filter(|&index| {
            let live = &stack(state)[index];
            live.id == parent.id && live.instruction == parent.instruction && live.targets_checked
                && live.object.controller == parent.object.controller
                && live.object.kind == parent.object.kind && live.object.program == parent.object.program
                && live.object.source == parent.object.source
        })
        .ok_or_else(|| invalid_state("Stack copy lost its resolving parent"))?;
    let copy = copy_stack_item(catalog, state, original, parent.object.controller, targets)?;
    if let Some(copy) = copy {
        if !matches!(stack(state).get(parent_index..), Some([live, new])
            if live.id == parent.id && new.id == copy && new.is_copy)
        {
            return Err(invalid_state("Stack copy changed its resolving parent or placement"));
        }
        state.scheduler.stack.swap(parent_index, parent_index + 1);
    }
    Ok(copy)
}

fn is_awaken_spell_copy(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.is_copy && entry.object.kind == StackKind::Spell
        && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| matches!(ability.kind, AbilityKind::AwakenedSpell { .. }))
}

fn is_announced_exile_copy(catalog: &Catalog, entry: &StackEntry) -> bool {
    entry.is_copy && entry.object.kind == StackKind::Spell
        && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| ability.instructions == [Operation::ExileAnnouncedSpells])
}

pub(super) fn valid_awaken_copy(catalog: &Catalog, state: &State, entry: &StackEntry) -> bool {
    is_awaken_spell_copy(catalog, entry)
        && copied_spell_announcement_origin(catalog, state, entry, None).is_some()
}

/// Find the exact prior placement that authorized a retained spell program and targets.
fn copied_spell_announcement_origin(
    catalog: &Catalog, state: &State, entry: &StackEntry, arrival: Option<&ZoneArrival>,
) -> Option<events::EventId> {
    let awaken = is_awaken_spell_copy(catalog, entry);
    if !(awaken || is_announced_exile_copy(catalog, entry)) || entry.paid_cost.is_some()
        || entry.action_announcement.is_some() || entry.trigger_occurrence.is_some()
    {
        return None;
    }
    let source = entry.object.source?;
    let mut row = events::event_at(state, entry.public_announcement?)?;
    // Retirement follows the committed move and may use only that move's
    // immediate synthetic successor. The live path still checks the stack source.
    let (occurrence, zone) = if let Some(arrival) = arrival {
        let movement = events::event_at(state, arrival.event)?;
        if arrival.previous != source || arrival.departure.object != source
            || arrival.departure.origin != Zone::Stack
            || arrival.departure.definition != entry.object.program.card
            || arrival.departure.controller != entry.object.controller
            || arrival.departure.physical.is_some()
            || arrival.destination == Zone::Stack || arrival.event <= row.id
            || arrival.object.id != source.id
            || source.incarnation.checked_add(1) != Some(arrival.object.incarnation)
            || !matches!(&movement.kind, EventKind::ZoneChanged {
                from: Some(previous), origin: Zone::Stack, to, destination, ..
            } if *previous == source && *destination == arrival.destination
                && to.is_none_or(|arrived| arrived == arrival.object))
        {
            return None;
        }
        (arrival.object, arrival.destination)
    } else {
        (source, Zone::Stack)
    };
    let card = if arrival.is_some() {
        state.object_lki(occurrence).ok()?
    } else {
        crate::game::state::ObjectLki::from(state.object(occurrence).ok()?)
    };
    let form = card.copied_token_form.as_ref()?;
    if card.kind != ObjectKind::Copy || card.zone != zone || (arrival.is_none() && card.face_down)
        || card.definition != entry.object.program.card || form.definition != entry.object.program.card
        || form.additional_type.is_some() || form.exception.is_some()
        || !matches!(&row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack, controller, disclosure: Some(disclosure),
        }) if *stack == entry.id && *controller == entry.object.controller
            && disclosure.source == source && disclosure.program == entry.object.program
            && disclosure.basis == StackDisclosureBasis::PublicSource)
    {
        return None;
    }
    let origin = row.cause?;
    let mut declarations = events::journal(state).iter().filter_map(|proof| match &proof.kind {
        EventKind::Scheduler(SchedulerEvent::AwakenCopyDeclared { stack, controller, targets })
            if awaken && *stack == entry.id && *controller == entry.object.controller
                && proof.cause == Some(origin) && proof.id < row.id => Some(targets),
        EventKind::Scheduler(SchedulerEvent::StackExileCopyDeclared { stack, controller, targets })
            if !awaken && *stack == entry.id && *controller == entry.object.controller
                && proof.cause == Some(origin) && proof.id < row.id => Some(targets),
        _ => None,
    });
    if declarations.next().is_none_or(|targets| !restored_target_matches(catalog, state, entry, targets))
        || declarations.next().is_some()
    {
        return None;
    }
    if !awaken {
        let groups = &entry.triggered_target_groups;
        let [group] = groups.as_slice() else { return None };
        if group.group.0 != 0 || !group.controllers.is_empty() || usize::from(group.count) != entry.object.targets.len()
            || !entry.object.targets.iter().all(|target| matches!(target, Target::Stack { stack } if *stack != entry.id))
        {
            return None;
        }
    }
    let mut current_source = source;
    let mut current_controller = entry.object.controller;
    let mut first = true;
    loop {
        let parent = events::event_at(state, row.cause?).filter(|p| p.id < row.id)?;
        match &parent.kind {
            EventKind::Scheduler(SchedulerEvent::StackAdded { controller, disclosure: Some(disclosure), .. })
                if disclosure.program == entry.object.program
                    && disclosure.basis == StackDisclosureBasis::PublicSource
                    && disclosure.source != current_source
                    && (!first || disclosure.source == form.source) =>
            {
                first = false;
                current_source = disclosure.source;
                current_controller = *controller;
                row = parent;
            }
            EventKind::SpellCast { source, ability, seat, .. }
                if !first && *source == current_source && *seat == current_controller
                    && entry.object.program.ability.as_ref() == Some(ability) =>
            {
                return Some(origin);
            }
            _ => return None,
        }
    }
}

fn trigger_transform_body(
    catalog: &Catalog,
    ability: &str,
    reflexive: &[Operation],
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let mut guarded = false;
    let mut scan = |body: &[Operation]| {
        visit_instruction_paths(body, |_, operation| {
            guarded |= matches!(operation, Operation::Transform { target: None }
                | Operation::ReanimateAttachmentDeparture { transformed: true, .. }
                | Operation::ReanimateContextCardLki { transformed_entry: true, .. });
        })
        .map_err(invalid_state)
    };
    scan(reflexive)?;
    if let Some(definition) = catalog.ability(ability) {
        for body in definition.all_instruction_bodies() {
            scan(body)?;
        }
    }
    Ok(guarded)
}

pub(crate) fn original_source_transform_cause(
    state: &State,
    entry: &StackEntry,
) -> Result<events::EventId, Error> {
    original_trigger_cause(state, entry)
        .map_err(|_| invalid_state("Source transform lost its original trigger occurrence"))
}

/// Recover the original trigger occurrence through committed copy declarations.
pub(crate) fn original_trigger_cause(
    state: &State,
    entry: &StackEntry,
) -> Result<events::EventId, Error> {
    let malformed = || invalid_state("Copied trigger lost its original occurrence");
    if entry.object.kind != StackKind::TriggeredAbility {
        return Err(malformed());
    }
    if !entry.is_copy {
        return entry.trigger_occurrence.map(|receipt| receipt.cause)
            .filter(|cause| events::event_at(state, *cause).is_some())
            .ok_or_else(malformed);
    }
    let rows = events::journal(state);
    let announcement = |id| rows.iter().rev().find(|row| matches!(
        row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == id
    ));
    let mut id = entry.id;
    let mut placed = announcement(id).ok_or_else(malformed)?;
    while placed.cause.is_none() {
        let edge = rows.iter().rev().find(|row| row.id < placed.id && matches!(
            row.kind, EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { stack, .. }) if stack == id
        )).ok_or_else(malformed)?;
        let EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { original, controller, .. })
            = &edge.kind else { return Err(malformed()) };
        if *original >= id || (id == entry.id && *controller != entry.object.controller) {
            return Err(malformed());
        }
        id = *original;
        placed = announcement(id)
            .filter(|row| row.id < edge.id && edge.cause == Some(row.id))
            .ok_or_else(malformed)?;
    }
    let cause = placed.cause.filter(|cause| events::event_at(state, *cause).is_some()).ok_or_else(malformed)?;
    let declaration = rows.iter().rev().find_map(|row| match &row.kind {
        EventKind::Scheduler(SchedulerEvent::TriggerDeclared { stack, occurrence, .. })
            if *stack == id && row.id < placed.id && row.cause == Some(cause)
                && occurrence.cause == cause => Some(occurrence),
        _ => None,
    }).ok_or_else(malformed)?;
    let discovery = declaration.discovery
        .and_then(|id| events::event_at(state, id))
        .ok_or_else(malformed)?;
    if discovery.cause != Some(cause) || !matches!(&discovery.kind, EventKind::TriggerDiscovered { occurrence }
        if occurrence.id == declaration.id && occurrence.cause == cause
            && occurrence.source == entry.object.source
            && occurrence.card == entry.object.program.card
            && Some(&occurrence.ability) == entry.object.program.ability.as_ref())
    {
        return Err(malformed());
    }
    Ok(cause)
}

#[test]
fn source_transform_guard_resolves_copy_then_skips_the_original_trigger() {
    use crate::game::artifacts::{
        CardFaceDefinition, CardLayout, TriggerEvent, fixture_ability, fixture_card_provenance,
        fixture_catalog_v6,
    };
    use crate::game::combat::{AttackAssignment, AttackDeclaration, AttackRecipient, DeclaredAttack};
    use crate::game::effects::{EffectProgress, InstructionOutcome};
    use crate::game::layers::current_characteristics;
    use crate::game::state::{FaceState, Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};

    let a = SeatId(0);
    let b = SeatId(1);
    let card = "80d318f0-f857-4c0f-84cb-066362610aa2";
    let ability = format!("{card}:attack");
    let definition = CardDefinition {
        layout: CardLayout::Transform,
        secondary_face: Some(CardFaceDefinition {
            face_id: "other".into(),
            name: "Other Spirit".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec!["spirit".into()],
            power: Some(3),
            toughness: Some(3),
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![],
            mana_cost: None,
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![],
        }),
        snow: false,
        world: false,
        id: card.into(),
        name: "Guarded Spirit".into(),
        card_types: vec![CardType::Creature],
        legendary: false,
        basic: false,
        token: false,
        subtypes: vec!["spirit".into()],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![],
        colors: vec![],
        color_identity: vec![],
        mana_cost: Some(ManaCost { generic: 3, colored: [0; 6] }),
        aura_enchant: None,
        abilities: vec![
            fixture_ability(format!("{card}:spell"), AbilityKind::Spell, vec![], vec![]),
            fixture_ability(ability.clone(), AbilityKind::Triggered { event: TriggerEvent::SelfAttacked },
                vec![], vec![Operation::Transform { target: None }]),
        ],
        source: fixture_card_provenance(),
        saga_final_chapter: None,
    };
    let catalog = fixture_catalog_v6(vec![definition]).unwrap();
    let mut state = State::from_fixture(&catalog, Fixture {
        game_id: "source-transform-copy".into(),
        seed: 18,
        first_player: a,
        config: GameConfig::default(),
        players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
        cards: vec![FixtureCard { definition: card.into(), owner: a, controller: a,
            zone: Zone::Battlefield, tapped: false, commander: false }],
    }).unwrap();
    state.scheduler.turn.number = 1;
    state.scheduler.turn.active = a;
    state.scheduler.turn.step = super::Step::DeclareAttackers;
    let source = state.battlefield().next().unwrap().reference();
    let facts = current_characteristics(&state, &catalog, source).unwrap().unwrap();
    events::publish_attack_declaration(&mut state, &catalog, AttackDeclaration {
        active: a,
        members: vec![DeclaredAttack { had_counter: false, attached_attack_sources: vec![], facts,
            recipient: AttackRecipient::Player(b), commander: None, token: None,
            equipment: vec![], saddled: false }],
    }, vec![AttackAssignment { attacker: source, defender: b, permanent: None }]).unwrap();
    let TriggerProgress::Ready(mut ready) = events::next_triggers(&mut state, &[a, b]).unwrap() else {
        panic!("one trigger should require no ordering choice");
    };
    assert_eq!(ready.len(), 1);
    let triggered = ready.pop().unwrap();
    assert_eq!(triggered.ability, ability);
    let cause = triggered.cause;
    place_trigger(&catalog, &mut state, triggered, None).unwrap();
    let mut original = stack(&state).last().unwrap().clone();
    let copy_id = copy_stack_item(&catalog, &mut state, original.id, b, None).unwrap().unwrap();
    let mut copy = stack(&state).last().unwrap().clone();
    assert_eq!(copy.id, copy_id);
    validate_stack_receipt(&catalog, &state, &copy, catalog.ability(&ability).unwrap()).unwrap();
    assert_eq!(original_source_transform_cause(&state, &copy).unwrap(), cause);
    copy.targets_checked = true;
    original.targets_checked = true;

    let saved = serde_json::to_vec(&copy).unwrap();
    let restored: StackEntry = serde_json::from_slice(&saved).unwrap();
    assert_eq!(original_source_transform_cause(&state, &restored).unwrap(), cause);
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &restored).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Applied)));
    assert_eq!(state.face_state(source), Some(FaceState::Back));
    assert!(matches!(effects::resolve_next_instruction(&mut state, &catalog, &original).unwrap(),
        EffectProgress::Complete(InstructionOutcome::Skipped)));
    assert_eq!(state.face_state(source), Some(FaceState::Back));

    let mut stale = restored;
    stale.id = StackId(copy_id.0 + 1);
    assert!(original_source_transform_cause(&state, &stale).is_err());
}

fn cast_arrival_matches(state: &State, arrival: events::EventId, object: &StackObject) -> bool {
    match events::event_at(state, arrival).map(|event| &event.kind) {
        Some(EventKind::ZoneChanged { to, destination: Zone::Stack, .. }) =>
            to.is_some() && *to == object.source,
        Some(EventKind::Scheduler(SchedulerEvent::PreparedCopyMade {
            actor, carrier, source, ability, ..
        })) => *actor == object.controller && Some(*source) == object.source
            && Some(ability) == object.program.ability.as_ref()
            && state.copied_token_form(*source).is_some_and(|form|
                form.source == *carrier && form.definition == object.program.card),
        _ => false,
    }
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
    let paid_prepared = entry.paid_cost.as_ref().is_some_and(|paid|
        actions::prepared_cast::has_binding(state, catalog, entry, paid));
    let paid_cipher = super::child_cast::is_cipher_child(state, entry);
    if is_copy_spell && !paid_prepared && !paid_cipher {
        let is_prepared_face = entry.object.source.and_then(|source| state.object(source).ok())
            .is_some_and(|source| source.face_state() == crate::game::state::FaceState::Back
                && catalog.card(&source.definition).is_some_and(|definition|
                    definition.layout == crate::game::artifacts::CardLayout::Prepare));
        return if (!is_prepared_face || entry.is_copy) && receipt.is_none()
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
        || !receipt.cause.is_some_and(|arrival|
            arrival < receipt.id && cast_arrival_matches(state, arrival, &entry.object))
        || is_copy_spell != (paid_prepared || paid_cipher)
        || paid_prepared && !receipt.cause.is_some_and(|arrival| matches!(
            events::event_at(state, arrival).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::PreparedCopyMade { .. }))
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
    prepared_wards: Option<Vec<actions::PreparedWard>>,
) -> Result<(), Error> {
    let entry = stack(state)
        .last()
        .filter(|entry| entry.id == stack_id)
        .ok_or_else(|| invalid_state("Stack announcement lost its new entry"))?;
    let wards = match prepared_wards {
        Some(wards) => wards,
        None => actions::prepare_ward_triggers(
            state, catalog, controller, &entry.object.targets,
        )?,
    };
    if wards.iter().any(|ward| ward.controller == controller
        || !entry.object.targets.contains(&Target::Object { object: ward.source }))
    {
        return Err(invalid_state("Ward observation changed its announced target"));
    }
    let check_crime = catalog.schema_version() >= 6
        && events::has_event_time(state)
        && !entry.object.targets.is_empty()
        && (!entry.is_copy || entry.object.kind == StackKind::TriggeredAbility);
    let disclosure = entry.object.source.and_then(|source| {
        let basis = if let Some(event) = public_activation {
            StackDisclosureBasis::PublicActivation { event }
        } else if super::miracle::disclosed_origin(catalog, state, entry, source)
            || effects::cipher::disclosed_origin(state, catalog, entry, source)
            || super::runestone::disclosed_copy(state, catalog, entry, source)
            || super::top_library_cast::disclosed_ripple_copy(state, catalog, entry, source)
            || effects::venture_wizard::disclosed_copy(state, catalog, entry, source)
            || effects::bounded_hand_cast::disclosed_equipped_parent(state, catalog, entry, source, cause)
            // The old battlefield incarnation is no longer live, but its
            // public death is still the exact cause of this Discover trigger.
            || (entry.object.kind == StackKind::TriggeredAbility && !entry.is_copy
                && entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                    .is_some_and(|ability| ability.terminal_optional_death_discover(0).is_some())
                && events::departure(state, source).is_some_and(|departure|
                    departure.before.object == source && departure.before.origin == Zone::Battlefield
                    && departure.destination == Zone::Graveyard && Some(departure.event) == cause
                    && departure.before.definition == entry.object.program.card
                    && events::event_at(state, departure.event).is_some_and(|row|
                        matches!(row.kind, EventKind::ZoneChanged { from: Some(old), .. } if old == source))))
        {
            StackDisclosureBasis::PublicSource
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
            declared_modes: actions::graveyard_flashback::disclosed_modes(catalog, entry),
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
    events::occurrences::publish_ward_triggers(state, announced, stack_id, controller, wards)?;
    Ok(())
}

/// CR 115.7. Preserve the original announcement, including any cast-time
/// payment and crime history. Each change is a later stack mutation.
pub(crate) fn change_single_target(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, original: StackId,
    previous: Target, replacement: Target, any_stack_item: bool,
) -> Result<(), Error> {
    let actor = entry.object.controller;
    let announcement = entry.public_announcement
        .ok_or_else(|| invalid_state("Target change lacks its resolving announcement"))?;
    let spell = stack(state).iter().find(|item| item.id == original)
        .ok_or_else(|| invalid_state("Targeted spell disappeared"))?;
    if stack(state).last() != Some(entry) || !entry.targets_checked
        || original == entry.id || !live(state, actor)
        || entry.object.targets != [Target::Stack { stack: original }]
        || (!any_stack_item && spell.object.kind != StackKind::Spell) || spell.targets_checked
        || spell.object.targets != [previous] || previous == replacement
        || !entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(|ability| target_change_authority(ability, any_stack_item)
                || (any_stack_item && entry.instruction == 0
                    && ability.single_mode_stack_change().is_some_and(|mode|
                        entry.triggered_modes.is_empty()
                            && entry.paid_cost.as_ref().is_some_and(|paid|
                                paid.declaration.modes() == [mode.id]))))
        || !(if any_stack_item {
            effects::legal_stack_single_change(state, catalog, spell, replacement)?
        } else {
            effects::legal_single_change(state, catalog, spell, &replacement)?
        })
    {
        return Err(invalid_state("Invalid mandatory stack target change"));
    }
    validate_public_announcement(catalog, state, entry)?;
    let spell_controller = spell.object.controller;
    let wards = actions::prepare_ward_triggers(state, catalog, spell_controller, &[replacement])?;
    let index = stack(state).iter().position(|item| item.id == original)
        .ok_or_else(|| invalid_state("Targeted spell is no longer active"))?;
    let event = if any_stack_item {
        SchedulerEvent::StackSingleTargetChanged {
            actor, resolver: entry.id, stack: original, previous, replacement,
        }
    } else {
        SchedulerEvent::SpellTargetChanged {
            actor, resolver: entry.id, stack: original, previous, replacement,
        }
    };
    let changed = events::emit_caused(state, announcement, EventKind::Scheduler(event))?;
    state.scheduler.stack[index].object.targets[0] = replacement;
    events::occurrences::publish_ward_triggers(state, changed, original, spell_controller, wards)?;
    Ok(())
}

fn has_optional_retarget_authority(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::Operation;
    !ability.has_mode_shape() && (
        matches!(ability.kind, AbilityKind::Spell)
            && matches!(ability.instructions.as_slice(), [Operation::ChooseNewStackTargets]
                | [Operation::ChooseNewStackTargets, Operation::CopyStackItem { .. }])
        || matches!(ability.kind, AbilityKind::Activated { .. } | AbilityKind::Triggered { .. })
            && matches!(ability.instructions.as_slice(), [Operation::RedirectStackTargetToSource { .. }])
    )
}

pub(crate) fn change_stack_targets(
    state: &mut State, catalog: &Catalog, resolver: &StackEntry,
    original: StackId, replacements: Vec<Target>,
) -> Result<bool, Error> {
    let announcement = resolver.public_announcement
        .ok_or_else(|| invalid_state("Optional target change lacks its resolving announcement"))?;
    let entry = stack(state).iter().find(|item| item.id == original)
        .ok_or_else(|| invalid_state("Retargeted item disappeared"))?;
    if stack(state).last() != Some(resolver) || !resolver.targets_checked
        || original == resolver.id || entry.targets_checked || resolver.instruction != 0
        || resolver.object.targets != [Target::Stack { stack: original }]
        || !resolver.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
            .is_some_and(has_optional_retarget_authority)
    {
        return Err(invalid_state("Invalid optional stack target change"));
    }
    validate_public_announcement(catalog, state, resolver)?;
    let source_directed = resolver.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
        .is_some_and(is_source_directed_retarget);
    if source_directed && (!source_change_shape(&entry.object.targets, &replacements, resolver.object.source)
        || resolver.object.source.is_none_or(|source|
            !state.object(source).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)))
    {
        return Err(invalid_state("Source retarget changed more than one occurrence or lost its source"));
    }
    let rebound = effects::validate_replacements(state, catalog, entry, &replacements)?;
    let previous = entry.object.targets.clone();
    if previous == replacements {
        return Ok(false);
    }
    let controller = entry.object.controller;
    let newly_targeted: Vec<_> = replacements.iter().copied()
        .filter(|target| !previous.contains(target)).collect();
    let wards = actions::prepare_ward_triggers(state, catalog, controller, &newly_targeted)?;
    let index = stack(state).iter().position(|item| item.id == original)
        .ok_or_else(|| invalid_state("Retargeted item is no longer active"))?;
    let changed = events::emit_caused(state, announcement, EventKind::Scheduler(
        SchedulerEvent::StackTargetsChanged {
            actor: resolver.object.controller, resolver: resolver.id, stack: original,
            previous, replacements: replacements.clone(),
            rebound_groups: (!rebound.is_empty()).then_some(rebound),
        }
    ))?;
    state.scheduler.stack[index].object.targets = replacements;
    events::occurrences::publish_ward_triggers(state, changed, original, controller, wards)?;
    Ok(true)
}

fn is_source_directed_retarget(ability: &AbilityDefinition) -> bool {
    matches!(ability.instructions.as_slice(), [Operation::RedirectStackTargetToSource { .. }])
}

fn source_change_shape(previous: &[Target], replacements: &[Target], source: Option<crate::game::state::ObjectRef>) -> bool {
    let Some(source) = source else { return false };
    let moved: Vec<_> = previous.iter().zip(replacements)
        .filter_map(|(old, new)| (old != new).then_some(*new)).collect();
    previous.len() == replacements.len() && moved == [Target::Object { object: source }]
}

fn replay_group_retarget_resolver(
    state: &State, catalog: &Catalog, placement: &events::Event, resolver: StackId,
    disclosure: &PublicStackAnnouncement, actor: SeatId, target: StackId,
    previous: &[Target], replacements: &[Target],
) -> bool {
    let Some(ability) = disclosure.program.ability.as_deref().and_then(|id| catalog.ability(id)) else {
        return false;
    };
    if !has_optional_retarget_authority(ability) { return false; }
    if !is_source_directed_retarget(ability) {
        return modal_stack_change_announced(state, placement.cause, disclosure, actor, target);
    }
    if !source_change_shape(previous, replacements, Some(disclosure.source)) { return false; }
    if let StackDisclosureBasis::PublicActivation { event } = disclosure.basis {
        return event < placement.id && matches!(events::event_at(state, event).map(|row| &row.kind),
            Some(EventKind::AbilityActivated { seat, source, ability: actual, targets, .. })
                if *seat == actor && *source == disclosure.source && actual == &ability.id
                    && targets.as_slice() == [Target::Stack { stack: target }]);
    }
    let Some(cause) = placement.cause else { return false };
    events::journal(state).iter().any(|declared| {
        if declared.id >= placement.id || declared.cause != Some(cause) { return false; }
        let EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
            stack, controller, occurrence, targets, ..
        }) = &declared.kind else { return false; };
        *stack == resolver && *controller == actor && occurrence.cause == cause
            && targets.as_slice() == [Target::Stack { stack: target }]
            && occurrence.discovery.and_then(|id| events::event_at(state, id)).is_some_and(|row| {
                row.id < declared.id && row.cause == Some(cause)
                    && matches!(&row.kind, EventKind::TriggerDiscovered { occurrence: trigger }
                        if trigger.id == occurrence.id && trigger.source == Some(disclosure.source)
                            && trigger.controller == actor && trigger.card == disclosure.program.card
                            && trigger.ability == ability.id)
            })
    })
}

fn target_change_authority(ability: &AbilityDefinition, any_stack_item: bool) -> bool {
    if any_stack_item {
        return matches!(ability.instructions.as_slice(), [Operation::ChangeSingleStackTarget]);
    }
    matches!(ability.instructions.as_slice(), [payment] if payment.is_retarget_payment())
        || matches!(ability.instructions.as_slice(), [Operation::ChangeSingleSpellTarget]
            | [Operation::ChangeSingleSpellTarget, Operation::LoseLifeForTargetSpellManaValue])
}

fn modal_stack_change_announced(
    state: &State,
    cast: Option<events::EventId>,
    disclosure: &PublicStackAnnouncement,
    actor: SeatId,
    original: StackId,
) -> bool {
    matches!(cast.and_then(|id| events::event_at(state, id)).map(|row| &row.kind),
        Some(EventKind::SpellCast { seat, source, ability, targets, .. })
            if *seat == actor && *source == disclosure.source
                && disclosure.program.ability.as_ref() == Some(ability)
                && targets.as_slice() == [Target::Stack { stack: original }])
}

fn changed_target(previous: Target, replacement: Target, current: Target) -> Option<Target> {
    (previous == current && previous != replacement).then_some(replacement)
}

/// The immutable SpellCast row remains authoritative for the initial target.
/// Reconstruct the live target through causally bound, distinct resolver events.
pub(super) fn restored_action_matches(
    catalog: &Catalog, state: &State, entry: &StackEntry, event: &EventKind,
) -> bool {
    let targets = match event {
        EventKind::SpellCast { targets, .. } | EventKind::AbilityActivated { targets, .. } => targets,
        _ => return action_matches(entry, event),
    };
    let mut initial = entry.clone();
    initial.object.targets.clone_from(targets);
    action_matches(&initial, event) && restored_target_matches(catalog, state, entry, targets)
}

pub(crate) fn restored_target_matches(catalog: &Catalog, state: &State, entry: &StackEntry, targets: &[Target]) -> bool {
    if !super::retarget_groups::valid_history(catalog, state, entry) { return false; }
    let action = entry.action_announcement.or(entry.trigger_declaration);
    let historical_copy = (entry.is_copy && entry.object.program.ability.as_deref()
        .and_then(|id| catalog.ability(id)).is_some_and(|body|
            matches!(body.kind, AbilityKind::AwakenedSpell { .. })))
        .then_some(entry.public_announcement).flatten();
    replay_targets(catalog, state, TargetHistory {
        stack: entry.id,
        kind: entry.object.kind,
        controller: entry.object.controller,
        single_anchor: action.or(historical_copy),
        group_anchor: action.or(entry.public_announcement),
        placement: None,
        before: None,
    }, targets, &entry.object.targets)
}

/// Check the actual target at a resolution receipt, even after its spell has
/// left the stack. The caller must authenticate the first target declaration.
pub(crate) fn historical_spell_targets_match(
    catalog: &Catalog,
    state: &State,
    placement: &events::Event,
    receipt: events::EventId,
    initial: &[Target],
    expected: &[Target],
) -> bool {
    let EventKind::Scheduler(SchedulerEvent::StackAdded { stack, controller, .. }) = placement.kind else {
        return false;
    };
    if placement.id >= receipt || events::event_at(state, placement.id) != Some(placement)
        || events::event_at(state, receipt).is_none()
    {
        return false;
    }
    replay_targets(catalog, state, TargetHistory {
        stack,
        kind: StackKind::Spell,
        controller,
        single_anchor: Some(placement.id),
        group_anchor: Some(placement.id),
        placement: Some(placement.id),
        before: Some(receipt),
    }, initial, expected)
}

struct TargetHistory {
    stack: StackId,
    kind: StackKind,
    controller: SeatId,
    single_anchor: Option<events::EventId>,
    group_anchor: Option<events::EventId>,
    placement: Option<events::EventId>,
    before: Option<events::EventId>,
}

fn replay_targets(
    catalog: &Catalog, state: &State, history: TargetHistory,
    targets: &[Target], expected: &[Target],
) -> bool {
    let mut restored = targets.to_vec();
    let mut resolvers = BTreeSet::new();
    for row in events::journal(state) {
        if history.before.is_some_and(|before| row.id >= before) {
            break;
        }
        if history.placement.is_some_and(|placement| row.id <= placement) {
            continue;
        }
        if history.placement.is_some() && matches!(row.kind,
            EventKind::Scheduler(
                SchedulerEvent::StackResolved { stack: gone }
                | SchedulerEvent::StackFizzled { stack: gone, .. }
                | SchedulerEvent::StackCountered { stack: gone, .. }
                | SchedulerEvent::StackRemovedByEffect { stack: gone, .. }
            ) if gone == history.stack)
        {
            return false;
        }
        if let EventKind::Scheduler(SchedulerEvent::StackTargetsChanged {
            actor, resolver, stack, previous, replacements, ..
        }) = &row.kind {
            if *stack != history.stack { continue; }
            let Some(parent) = row.cause.and_then(|id| events::event_at(state, id)) else { return false; };
            let EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack: added, controller, disclosure: Some(disclosure),
            }) = &parent.kind else { return false; };
            if *resolver == history.stack || added != resolver || actor != controller
                || !resolvers.insert(*resolver) || parent.id >= row.id
                || history.group_anchor.is_none_or(|id| id >= parent.id)
                || !replay_group_retarget_resolver(state, catalog, parent, *resolver, disclosure,
                    *actor, *stack, previous, replacements)
                || *previous != restored || previous.len() != replacements.len()
                || previous == replacements
                || replacements.iter().zip(previous).any(|(new, old)|
                    new != old && matches!(new, Target::Stack { stack } if *stack == history.stack))
            {
                return false;
            }
            restored.clone_from(replacements);
            continue;
        }
        let (any_stack_item, stack, actor, resolver, previous, replacement) = match &row.kind {
            EventKind::Scheduler(SchedulerEvent::SpellTargetChanged {
                stack, actor, resolver, previous, replacement,
            }) => (false, stack, actor, resolver, previous, replacement),
            EventKind::Scheduler(SchedulerEvent::StackSingleTargetChanged {
                stack, actor, resolver, previous, replacement,
            }) => (true, stack, actor, resolver, previous, replacement),
            _ => continue,
        };
        if *stack != history.stack { continue; }
        if !any_stack_item && history.kind != StackKind::Spell { return false; }
        let Some(parent) = row.cause.and_then(|id| events::event_at(state, id)) else { return false };
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: added, controller, disclosure: Some(disclosure),
        }) = &parent.kind else { return false };
        if *resolver == history.stack || added != resolver || actor != controller
            || !resolvers.insert(*resolver) || parent.id >= row.id
            || history.single_anchor
                .is_none_or(|id| id >= parent.id)
            || !disclosure.program.ability.as_deref().and_then(|id| catalog.ability(id))
                .is_some_and(|ability| target_change_authority(ability, any_stack_item)
                    || (any_stack_item && ability.single_mode_stack_change().is_some()
                        && modal_stack_change_announced(state, parent.cause,
                            disclosure, *actor, *stack)))
            || matches!(replacement, Target::Stack { stack } if *stack == history.stack)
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
                }) if payer == history.controller && by == *resolver && changed == history.stack)
        }) { return false; }
        let [current] = restored.as_mut_slice() else { return false; };
        let Some(next) = changed_target(*previous, *replacement, *current) else { return false; };
        *current = next;
    }
    restored == expected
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

fn verified_public_announcement(
    catalog: &Catalog, state: &State, entry: &StackEntry, arrival: Option<&ZoneArrival>,
) -> Option<()> {
    let at = entry.public_announcement?;
    let event = events::event_at(state, at)?;
    if !super::copied_choices::valid_original(state, catalog, entry) { return None; }
    let events::EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure: Some(disclosure),
    }) = &event.kind
    else {
        return None;
    };
    let expected_cause = if super::copied_choices::stored_copy(state, entry.id).is_some() {
        let (cause, _) = super::copied_choices::checked(catalog, state, entry, arrival)?;
        if (is_awaken_spell_copy(catalog, entry) || is_announced_exile_copy(catalog, entry))
            && copied_spell_announcement_origin(catalog, state, entry, arrival) != Some(cause)
        {
            return None;
        }
        Some(cause)
    } else if is_awaken_spell_copy(catalog, entry) || is_announced_exile_copy(catalog, entry) {
        Some(copied_spell_announcement_origin(catalog, state, entry, arrival)?)
    } else if let Some(receipt) = entry.trigger_occurrence {
        Some(receipt.cause)
    } else if entry.object.kind == StackKind::Spell
        && (actions::uses_native_prepayment_placement(state)
            || entry.paid_cost.as_ref().is_some_and(|paid|
                paid.declaration.cast_method == crate::game::artifacts::CastMethod::Awaken)
            || super::copied_choices::has_original_choices(state, entry.id))
    {
        entry.action_announcement
    } else if entry.is_copy && entry.object.kind == StackKind::ActivatedAbility {
        events::occurrences::equipped_phasing_activation(state, entry).map(|(event, _)| event.id)
    } else {
        None
    };
    if *stack != entry.id
        || *controller != entry.object.controller
        || Some(disclosure.source) != entry.object.source
        || disclosure.program != entry.object.program
        || disclosure.declared_modes != actions::graveyard_flashback::disclosed_modes(catalog, entry)
        || event.cause != expected_cause
    {
        return None;
    }
    if matches!(entry.trigger_context, TriggerContext::Cipher { .. })
        && (disclosure.basis != StackDisclosureBasis::PublicSource
            || !effects::cipher::disclosed_origin(state, catalog, entry, disclosure.source))
    {
        return None;
    }
    if entry.is_copy && super::top_library_cast::is_ripple(catalog, entry)
        && (disclosure.basis != StackDisclosureBasis::PublicSource
            || !super::top_library_cast::disclosed_ripple_copy(state, catalog, entry, disclosure.source))
    {
        return None;
    }
    if entry.is_copy && super::runestone::is_room(catalog, entry)
        && (disclosure.basis != StackDisclosureBasis::PublicSource
            || !super::runestone::disclosed_copy(state, catalog, entry, disclosure.source))
    {
        return None;
    }
    if entry.is_copy && effects::venture_wizard::is_room(catalog, entry)
        && (disclosure.basis != StackDisclosureBasis::PublicSource
            || !effects::venture_wizard::disclosed_copy(state, catalog, entry, disclosure.source))
    {
        return None;
    }
    if let StackDisclosureBasis::PublicActivation { event } = disclosure.basis {
        if event >= at || !restored_action_matches(catalog, state, entry, &events::event_at(state, event)?.kind) {
            return None;
        }
    }
    Some(())
}

pub(super) fn validate_public_announcement(
    catalog: &Catalog, state: &State, entry: &StackEntry,
) -> Result<(), Error> {
    validate_terminal_public_announcement(catalog, state, entry, None)
}

pub(super) fn validate_terminal_public_announcement(
    catalog: &Catalog, state: &State, entry: &StackEntry, arrival: Option<&ZoneArrival>,
) -> Result<(), Error> {
    if (entry.public_announcement.is_some() || is_announced_exile_copy(catalog, entry)
        || super::copied_choices::stored_copy(state, entry.id).is_some()
        || (entry.is_copy && entry.object.kind == StackKind::Spell
            && (!entry.triggered_modes.is_empty() || !entry.triggered_target_groups.is_empty()
                || !entry.triggered_damage_shares.is_empty()
                || entry.object.program.ability.as_deref().and_then(|id| catalog.ability(id))
                    .is_some_and(|ability| ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0))))
        || matches!(entry.trigger_context, TriggerContext::Cipher { .. })
        || super::top_library_cast::is_ripple(catalog, entry)
        || (entry.is_copy && (super::runestone::is_room(catalog, entry)
            || effects::venture_wizard::is_room(catalog, entry))))
        && verified_public_announcement(catalog, state, entry, arrival).is_none()
    {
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
    verified_public_announcement(catalog, state, entry, None)?;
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

pub(super) fn validate_ward_stack(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    let invalid = || invalid_state("Ward stack entry lost its exact occurrence");
    let TriggerContext::Ward { against, .. } = entry.trigger_context else {
        return Err(invalid());
    };
    if catalog.schema_version() < 6 || against >= entry.id
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.object.program.ability.as_deref() != Some(events::occurrences::WARD_ABILITY)
        || !entry.object.targets.is_empty() || entry.instruction != 0
        || entry.action_announcement.is_some() || entry.paid_cost.is_some() || entry.note.is_some()
        || entry.trigger_declaration.is_some() || entry.trigger_source_damage.is_some()
        || !entry.reflexive_body.is_empty() || entry.reflexive_paid_x.is_some()
    {
        return Err(invalid());
    }
    let stack_added = |id| events::journal(state).iter().find(|row| {
        matches!(row.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == id)
    });
    let mut root = entry.id;
    let mut announced = stack_added(root).ok_or_else(invalid)?;
    if entry.is_copy {
        if entry.trigger_occurrence.is_some() || announced.cause.is_some() {
            return Err(invalid());
        }
        while announced.cause.is_none() {
            let receipt = events::journal(state).iter().find(|row| {
                row.id < announced.id && matches!(&row.kind,
                    EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { stack, targets, .. })
                        if *stack == root && targets.is_empty())
            }).ok_or_else(invalid)?;
            let EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared {
                original, controller, ..
            }) = &receipt.kind else { return Err(invalid()) };
            if *original >= root || (root == entry.id && *controller != entry.object.controller) {
                return Err(invalid());
            }
            root = *original;
            announced = stack_added(root)
                .filter(|row| receipt.cause == Some(row.id))
                .ok_or_else(invalid)?;
        }
    }
    let bound = announced.cause.ok_or_else(invalid)?;
    let discovery = events::journal(state).iter().find_map(|row| {
        match &row.kind {
            EventKind::TriggerDiscovered { occurrence } if row.cause == Some(bound) => Some(occurrence),
            _ => None,
        }
    }).ok_or_else(invalid)?;
    if (!entry.is_copy && (entry.trigger_occurrence != Some(TriggerReceiptId {
        id: discovery.id, cause: discovery.cause, discovery: discovery.discovery,
    }) || discovery.controller != entry.object.controller))
        || discovery.context != entry.trigger_context || discovery.card != entry.object.program.card
        || discovery.source != entry.object.source
        || events::occurrences::ward_receipt(state, discovery) != entry.ward_payment
        || entry.ward_payment.is_none()
    {
        return Err(invalid());
    }
    events::validate_trigger_receipt(state, catalog, discovery)?;
    Ok(())
}

fn uses_copy_occurrence(ability: &AbilityDefinition) -> bool {
    Operation::is_cast_entry_graveyard_exchange(&ability.instructions)
        || matches!(ability.instructions.as_slice(), [Operation::ReanimateObservedDeathWithForm { .. } | Operation::CreateTokensFromD20 { .. }])
}

fn is_power_cost_modifier(ability: &AbilityDefinition) -> bool {
    matches!(ability.instructions.as_slice(), [Operation::ModifyBoundPowerCostPermanent { .. }])
}

fn validate_power_cost_copy(
    catalog: &Catalog, state: &State, entry: &StackEntry, ability: &AbilityDefinition,
) -> Result<(), Error> {
    let invalid = || invalid_state("copied power cost trigger lost its original contributor");
    let TriggerContext::Tap { event } = entry.trigger_context else { return Err(invalid()); };
    let stack_added = |id| events::journal(state).iter().find(|row| matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if *stack == id));
    let mut id = entry.id;
    let mut current = stack_added(id).ok_or_else(invalid)?;
    let mut copied = false;
    while current.cause.is_none() {
        let copy = events::journal(state).iter().find(|row| row.id < current.id && matches!(&row.kind,
            EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { stack, targets, .. })
                if *stack == id && targets.is_empty())).ok_or_else(invalid)?;
        let EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared { original, controller, .. }) = &copy.kind
            else { return Err(invalid()); };
        if *original >= id || (!copied && *controller != entry.object.controller) { return Err(invalid()); }
        id = *original;
        current = stack_added(id).filter(|row| copy.cause == Some(row.id)).ok_or_else(invalid)?;
        copied = true;
    }
    let EventKind::Scheduler(SchedulerEvent::StackAdded { controller, .. }) = &current.kind
        else { return Err(invalid()); };
    if !copied || current.cause != Some(event) { return Err(invalid()); }
    let discovery = events::journal(state).iter().find_map(|row| match &row.kind {
        EventKind::TriggerDiscovered { occurrence }
            if row.id < current.id && occurrence.cause == event && occurrence.controller == *controller
            && occurrence.context == entry.trigger_context && occurrence.source == entry.object.source
            && occurrence.card == entry.object.program.card && occurrence.ability == ability.id => Some(occurrence),
        _ => None,
    }).ok_or_else(invalid)?;
    events::validate_trigger_receipt(state, catalog, discovery)?;
    Ok(())
}

// A granted trigger lives on its recipient. Consult the immutable
// discovery record, since the granting permanent can already have left.
fn granted_occurrence<'a>(state: &'a State, entry: &StackEntry) -> Option<&'a Trigger> {
    let receipt = entry.trigger_occurrence?;
    let row = events::event_at(state, receipt.discovery?)?;
    let EventKind::TriggerDiscovered { occurrence } = &row.kind else { return None };
    (occurrence.granted && !entry.is_copy && entry.object.kind == StackKind::TriggeredAbility
        && occurrence.id == receipt.id && occurrence.cause == receipt.cause
        && occurrence.discovery == receipt.discovery && row.cause == Some(receipt.cause)
        && occurrence.source == entry.object.source && occurrence.controller == entry.object.controller
        && occurrence.card == entry.object.program.card
        && Some(&occurrence.ability) == entry.object.program.ability.as_ref()
        && occurrence.context == entry.trigger_context && occurrence.source_damage == entry.trigger_source_damage
        && occurrence.reflexive_body == entry.reflexive_body && !entry.reflexive_body.is_empty()
        && occurrence.reflexive_paid_x == entry.reflexive_paid_x).then_some(occurrence)
}

pub(crate) fn granted_stack_program<'a>(
    catalog: &'a Catalog, state: &State, entry: &StackEntry,
) -> Option<&'a AbilityDefinition> {
    granted_occurrence(state, entry)?;
    effects::granted_definition(catalog, entry)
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
    if matches!(ability.kind, AbilityKind::Triggered {
        event: crate::game::artifacts::TriggerEvent::DungeonRoom { .. }
    }) && (!entry.reflexive_body.is_empty()
        || entry.reflexive_paid_x.is_some()
        || entry.ward_payment.is_some()
        || (!entry.is_copy && entry.trigger_declaration.is_none())
        || (entry.is_copy && entry.trigger_occurrence.is_some()))
    {
        return Err(invalid_state("room stack entry has inconsistent occurrence authority"));
    }
    if entry.is_copy && trigger_transform_body(catalog, &ability.id, &entry.reflexive_body)? {
        original_source_transform_cause(state, entry)?;
    }
    if entry.is_copy && uses_copy_occurrence(ability) {
        original_trigger_cause(state, entry)?;
    }
    let Some(receipt) = entry.trigger_occurrence else {
        if entry.is_copy && is_power_cost_modifier(ability) {
            return validate_power_cost_copy(catalog, state, entry, ability);
        }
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
    if let Some(granted) = granted_occurrence(state, entry) {
        if granted_stack_program(catalog, state, entry) != Some(ability) {
            return Err(invalid_state("Granted program differs from its discovery"));
        }
        return events::validate_trigger_receipt(state, catalog, granted).map_err(Error::from);
    }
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

/// Compute Storm (CR 702.40), Cascade (CR 702.85), and Rebound (CR 702.88)
/// hooks for an already-announced spell on the stack.
pub(crate) fn pending_stack_placement_hooks(
    catalog: &Catalog,
    state: &State,
    entry: &StackEntry,
) -> StackPlacementHooks {
    if entry.object.kind != StackKind::Spell
        || entry.object.source.and_then(|source| state.object(source).ok()).is_some_and(|card| card.face_down)
    {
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
        let active_face = entry.object.source.and_then(|source| state.object(source).ok())
            .map_or(crate::game::state::FaceState::Front, |source| source.face_state());
        let ability = entry.object.program.ability.as_deref();
        let price = ability.and_then(|id| catalog.face_for_ability(id)).map_or(card.mana_cost, |face| face.mana_cost);
        let units = ability.and_then(|id| catalog.ability(id)).and_then(|spell| spell.costs.as_ref())
            .map_or(0, |cost| u32::from(cost.x_units));
        price.and_then(|_| crate::game::layers::printed_mana_value_for_face(card, active_face, Zone::Stack)
            .checked_add(units.checked_mul(announced_x.unwrap_or(0))?))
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
    fn zone_color_follows_only_the_exact_resolving_permanent_spell() {
        use crate::game::artifacts::{ObjectPredicate, TargetRequirement, fixture_catalog_v6};
        use crate::game::effects::{resolve_next_instruction, validate_resolution_targets};
        use crate::game::layers::{current_characteristics, validate_journal};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let a = SeatId(0);
        let permanent = "20000000-0000-0000-0000-000000000461";
        let color_spell = "20000000-0000-0000-0000-000000000462";
        let mut artifact = test_card(permanent, vec![CardType::Artifact], Some(ManaCost {
            generic: 1, colored: [0, 0, 0, 1, 0, 0],
        }), vec![]);
        let permanent_ability = format!("{permanent}:spell");
        artifact.abilities = vec![fixture_ability(
            permanent_ability.clone(), AbilityKind::Spell, vec![], vec![],
        )];
        let mut changer = test_card(color_spell, vec![CardType::Instant], Some(ManaCost {
            generic: 1, colored: [0; 6],
        }), vec![]);
        let changer_ability = format!("{color_spell}:spell");
        changer.abilities = vec![fixture_ability(
            changer_ability.clone(), AbilityKind::Spell,
            vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Stack, Zone::Battlefield], ..Default::default()
            }}],
            vec![Operation::SetTargetZoneColor { target: 0, colors: vec![ManaColor::Blue] }],
        )];
        let catalog = fixture_catalog_v6(vec![artifact, changer]).unwrap();
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "exact-spell-color".into(), seed: 4, first_player: a, config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [permanent, color_spell].into_iter().map(|definition| FixtureCard {
                definition: definition.into(), owner: a, controller: a, zone: Zone::Hand,
                tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        let put_spell = |state: &mut State, id: &str, ability, targets| {
            let object = state.objects_in(a, Zone::Hand).iter()
                .find_map(|id_in_hand| state.card(*id_in_hand).filter(|card| card.definition == id))
                .unwrap().reference();
            let source = state.move_object(object, Zone::Stack, Some(a)).unwrap();
            let (stack_id, _) = insert_stack(state, StackObject {
                controller: a, kind: StackKind::Spell, source: Some(source),
                program: ProgramRef { card: id.into(), ability }, targets,
            }, TriggerContext::None, None, None, None).unwrap();
            (source, stack_id)
        };
        let (colored_spell, old_id) =
            put_spell(&mut state, permanent, Some(permanent_ability), Vec::new());
        let (_, _) = put_spell(&mut state, color_spell, Some(changer_ability), vec![Target::Stack { stack: old_id }]);
        let mut entry = stack(&state).last().unwrap().clone();
        let mut wrong = entry.clone();
        wrong.object.targets = vec![Target::Object { object: colored_spell }];
        assert!(!validate_resolution_targets(&state, &catalog, &wrong).unwrap());
        assert!(validate_resolution_targets(&state, &catalog, &entry).unwrap());
        entry.targets_checked = true;
        resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        let colors = |state: &State, object| current_characteristics(state, &catalog, object)
            .unwrap().unwrap().colors;
        assert_eq!(colors(&state, colored_spell), vec![ManaColor::Blue]);
        validate_journal(&state, &catalog).unwrap();

        let lacer = stack(&state).last().unwrap().clone();
        let retire = |state: &mut State, entry: &StackEntry, zone: Zone| {
            let proposal = events::ZoneProposal::for_object(state, entry.object.source.unwrap(), zone, None).unwrap();
            let arrival = events::move_stack_spell_zone(state, &catalog, entry, proposal).unwrap();
            let retired = state.scheduler.stack.pop().unwrap();
            assert_eq!(retired.id, entry.id);
            arrival.object
        };
        retire(&mut state, &lacer, Zone::Graveyard);
        assert_eq!(colors(&state, colored_spell), vec![ManaColor::Blue]);
        let copy_id = copy_stack_item(&catalog, &mut state, old_id, a, None).unwrap().unwrap();
        let copy = stack(&state).last().unwrap().clone();
        assert_eq!(copy.id, copy_id);
        assert_eq!(colors(&state, copy.object.source.unwrap()), vec![ManaColor::Red]);
        let copy_token = retire(&mut state, &copy, Zone::Battlefield);
        assert_eq!(colors(&state, copy_token), vec![ManaColor::Red]);
        let original = stack(&state).last().unwrap().clone();
        let arrived = retire(&mut state, &original, Zone::Battlefield);
        assert_eq!(colors(&state, arrived), vec![ManaColor::Blue]);
        validate_journal(&state, &catalog).unwrap();
        assert!(state.object(colored_spell).is_err());
        let proposal = events::ZoneProposal::for_object(&state, arrived, Zone::Graveyard, None).unwrap();
        let departed = events::move_zone(&mut state, &catalog, proposal).unwrap().object;
        assert_eq!(colors(&state, departed), vec![ManaColor::Red]);
        assert!(state.continuous_effects.is_empty());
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
