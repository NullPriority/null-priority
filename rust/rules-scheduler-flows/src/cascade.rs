//! CR 702.85. One occurrence per printed Cascade instance, with an optional resolving cast.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{
    PendingKind, ProgramRef, SchedulerEvent, StackEntry, StackKind, child_cast, invalid_state,
    stack,
};
use crate::game::artifacts::{CardDefinition, CardType, Catalog, Keyword};
use crate::game::events::{
    self, EventError, EventId, EventKind, Trigger, TriggerContext, TriggerSpec, ZoneOptions,
    ZoneProposal,
};
use crate::game::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection};
use crate::host::{DepartureDemand, PaymentQuote, SchedulerFlowsHost, Work, ZoneProgress};
use std::collections::{BTreeMap, BTreeSet};

mod grants;

pub const PROGRAM: &str = "rules:cascade";
pub const DECLINE_SLOT: &str = "cascade_decline";

pub fn is_program(program: &ProgramRef) -> bool {
    program.ability.as_deref() == Some(PROGRAM)
}

pub fn is_trigger(trigger: &Trigger) -> bool {
    trigger.ability == PROGRAM || matches!(trigger.context, TriggerContext::Cascade { .. })
}

struct CastFacts<'a> {
    card: &'a CardDefinition,
    actor: SeatId,
    source: ObjectRef,
    count: usize,
    ceiling: u32,
}

fn actual_cast<'a>(host: &dyn SchedulerFlowsHost, state: &State, catalog: &'a Catalog, cast: EventId) -> Option<CastFacts<'a>> {
    let EventKind::SpellCast {
        seat,
        source,
        ability,
        facts: Some(facts),
        announced_x,
        origin,
        ..
    } = &events::event_at(state, cast)?.kind
    else {
        return None;
    };
    if facts.reference != *source || facts.controller != *seat || facts.zone != Zone::Stack {
        return None;
    }
    let card = catalog.card_for_ability(ability)?;
    let face = catalog.face_for_ability(ability)?;
    let printed = face
        .keywords
        .iter()
        .filter(|word| **word == Keyword::Cascade)
        .count();
    let x_units = catalog
        .ability(ability)?
        .costs
        .as_ref()
        .map_or(0, |cost| u32::from(cost.x_units));
    let ceiling = facts
        .mana_value?
        .checked_add(x_units.checked_mul(announced_x.unwrap_or(0))?)?;
    let mut stack_facts = facts.clone();
    stack_facts.mana_value = Some(ceiling);
    let count = printed.checked_add(host.spell_grants_cascade_instances(
        state, cast, *seat, *origin, &stack_facts,
    ))?;
    (host.retained_object_definition(state, source.id) == Some(card.id.as_str())).then_some(CastFacts {
        card,
        actor: *seat,
        source: *source,
        count,
        ceiling,
    })
}

pub fn discover(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    cast: EventId,
) -> Result<(), EventError> {
    if catalog.schema_version() != 6
        || !host.uses_native_prepayment_placement(state)
    {
        return Ok(());
    }
    let Some(facts) = actual_cast(host, state, catalog, cast) else {
        return Ok(());
    };
    let granted = grants::lock(host, state, catalog, cast, facts.actor, facts.ceiling)?;
    let count = u16::try_from(facts.count)
        .ok()
        .and_then(|printed| printed.checked_add(granted))
        .ok_or(EventError::Invalid("too many Cascade instances"))?;
    let pending = (0..count)
        .map(|ordinal| {
            (
                TriggerSpec {
                    source: Some(facts.source),
                    controller: facts.actor,
                    card: facts.card.id.clone(),
                    ability: PROGRAM.into(),
                },
                TriggerContext::Cascade {
                    event: cast,
                    ordinal,
                    ceiling: facts.ceiling,
                },
                None,
            )
        })
        .collect();
    host.enqueue_trigger_discoveries(state, cast, pending)
}

pub fn validate_trigger(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
) -> Result<(), EventError> {
    let invalid = || EventError::Invalid("Cascade discovery changed its exact cast or instance");
    let TriggerContext::Cascade {
        event,
        ordinal,
        ceiling,
    } = trigger.context
    else {
        return Err(invalid());
    };
    let facts = actual_cast(host, state, catalog, event).ok_or_else(invalid)?;
    let (granted, lock) = grants::count(host, state, catalog, event, facts.actor, facts.ceiling)?;
    if catalog.schema_version() != 6 || event != trigger.cause
        || usize::from(ordinal) >= facts.count + granted || ceiling != facts.ceiling
        || lock.is_some_and(|at| trigger.discovery.is_none_or(|discovery| discovery <= at))
        || trigger.ability != PROGRAM || trigger.card != facts.card.id
        || trigger.source != Some(facts.source) || trigger.controller != facts.actor
        || trigger.granted || trigger.source_damage.is_some()
        || !trigger.reflexive_body.is_empty() || trigger.reflexive_paid_x.is_some()
        || !trigger.discovery.and_then(|at| events::event_at(state, at)).is_some_and(|row|
            row.cause == Some(event) && matches!(&row.kind,
                EventKind::TriggerDiscovered { occurrence } if occurrence == trigger))
        || events::events_after(state, event).iter().filter(|row|
            row.cause == Some(event) && matches!(&row.kind,
                EventKind::TriggerDiscovered { occurrence }
                    if matches!(occurrence.context, TriggerContext::Cascade { ordinal: n, .. } if n == ordinal)))
            .count() != 1
    {
        return Err(invalid());
    }
    Ok(())
}

// Each same-spell instance has its own declaration. The public announcement
// alone cannot distinguish two untargeted Cascade triggers from one cast.
fn parent_trigger<'a>(
    host: &dyn SchedulerFlowsHost,
    state: &'a State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
) -> Option<&'a Trigger> {
    let row = events::event_at(state, announcement)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack,
        controller,
        disclosure: Some(info),
    }) = &row.kind
    else {
        return None;
    };
    if *stack != parent || !is_program(&info.program) {
        return None;
    }
    let cast = row.cause?;
    let mut declarations = events::events_after(state, cast)
        .iter()
        .take_while(|row| row.id < announcement)
        .filter_map(|row| match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                stack,
                controller: actor,
                occurrence,
                modes,
                target_groups,
                targets,
                damage_shares,
            }) if *stack == parent => (row.cause == Some(cast)
                && controller == actor
                && occurrence.cause == cast
                && modes.is_empty()
                && target_groups.is_empty()
                && targets.is_empty()
                && damage_shares.is_empty())
            .then_some(occurrence),
            _ => None,
        });
    let receipt = declarations.next()?;
    if declarations.next().is_some() {
        return None;
    }
    let discovered = events::event_at(state, receipt.discovery?)?;
    let EventKind::TriggerDiscovered { occurrence } = &discovered.kind else {
        return None;
    };
    (occurrence.id == receipt.id
        && occurrence.controller == *controller
        && occurrence.source == Some(info.source)
        && occurrence.card == info.program.card
        && validate_trigger(host, state, catalog, occurrence).is_ok())
    .then_some(occurrence)
}

pub fn validate_stack(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<(), Error> {
    let fail = || invalid_state("Cascade stack entry differs from its exact cast trigger");
    let receipt = entry.trigger_occurrence.ok_or_else(fail)?;
    let trigger = parent_trigger(
        host,
        state,
        catalog,
        entry.public_announcement.ok_or_else(fail)?,
        entry.id,
    )
    .ok_or_else(fail)?;
    if entry.object.kind != StackKind::TriggeredAbility || entry.is_copy
        || entry.object.source != trigger.source || entry.object.controller != trigger.controller
        || entry.object.program.card != trigger.card || entry.trigger_context != trigger.context
        || receipt.id != trigger.id || receipt.cause != trigger.cause || receipt.discovery != trigger.discovery
        || !state.player(entry.object.controller)?.in_game || !entry.object.targets.is_empty()
        || entry.instruction != 0 || entry.paid_cost.is_some() || entry.action_announcement.is_some()
        || entry.ward_payment.is_some() || entry.note.is_some() || !entry.reflexive_body.is_empty()
        || entry.reflexive_paid_x.is_some() || entry.trigger_source_damage.is_some()
        || !entry.triggered_modes.is_empty() || !entry.triggered_target_groups.is_empty()
        || !entry.triggered_damage_shares.is_empty() || entry.previous_effect_result.is_some()
        || entry.counter_target_snapshot.is_some()
        || (entry.targets_checked && !state.scheduler.pending.as_ref().is_some_and(|pending|
            matches!(pending.kind, PendingKind::CascadeCast { parent, .. } if parent == entry.id)))
    {
        return Err(fail());
    }
    host.validate_trigger_declaration(catalog, state, entry)?;
    host.validate_public_announcement(catalog, state, entry)
}

fn eligible(host: &dyn SchedulerFlowsHost, definition: &CardDefinition, ceiling: u32) -> bool {
    !definition.has_type(CardType::Land)
        && host.printed_mana_value_for_face(definition, FaceState::Front) < ceiling
}

struct Scan<'a> {
    actor: SeatId,
    ceiling: u32,
    hit: Option<ObjectRef>,
    missed: &'a [ObjectRef],
}

fn scan_at<'a>(
    host: &dyn SchedulerFlowsHost,
    state: &'a State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    scan: EventId,
) -> Option<Scan<'a>> {
    let trigger = parent_trigger(host, state, catalog, announcement, parent)?;
    let TriggerContext::Cascade { ceiling, .. } = trigger.context else {
        return None;
    };
    let row = events::event_at(state, scan)?;
    let EventKind::Scheduler(SchedulerEvent::CascadeScan {
        stack,
        actor,
        start,
        missed,
        hit,
    }) = &row.kind
    else {
        return None;
    };
    if *stack != parent
        || *actor != trigger.controller
        || row.cause != Some(announcement)
        || *start < announcement
        || *start >= scan
        || events::events_after(state, announcement)
            .iter()
            .filter(|row| {
                row.cause == Some(announcement)
                    && matches!(row.kind,
                EventKind::Scheduler(SchedulerEvent::CascadeScan { stack, .. }) if stack == parent)
            })
            .count()
            != 1
    {
        return None;
    }
    let mut seen = BTreeSet::new();
    let printed_matches = |object: ObjectRef, hit: bool| {
        state.card(object.id).is_some_and(|card| {
            card.owner == *actor
                && catalog
                    .card(&card.definition)
                    .is_some_and(|def| eligible(host, def, ceiling) == hit)
        })
    };
    if !missed
        .iter()
        .copied()
        .all(|object| seen.insert(object) && printed_matches(object, false))
        || hit.is_some_and(|object| !seen.insert(object) || !printed_matches(object, true))
    {
        return None;
    }
    let actual = events::events_after(state, *start)
        .iter()
        .take_while(|event| event.id < scan)
        .filter_map(|row| match row.kind {
            EventKind::ZoneChanged {
                origin: Zone::Library,
                destination: Zone::Exile,
                to: Some(object),
                ..
            } if row.cause == Some(announcement) => Some(object),
            _ => None,
        });
    actual
        .eq(missed.iter().copied().chain(hit.iter().copied()))
        .then_some(Scan {
            actor: *actor,
            ceiling,
            hit: *hit,
            missed,
        })
}

fn checked_move(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    proposals: Vec<ZoneProposal>,
    cause: EventId,
    demands: BTreeMap<ObjectRef, DepartureDemand>,
) -> Result<Vec<events::ZoneArrival>, Error> {
    let options = ZoneOptions {
        cause: Some(cause),
        ..ZoneOptions::default()
    };
    let ZoneProgress::Complete(draft) =
        host.prepare_zone_with_options(state, catalog, proposals, options)?
    else {
        return Err(Error::unsupported(
            "cascade.zone_change",
            "Cascade",
            "the zone movement requires its own replacement continuation",
        ));
    };
    Ok(host.commit_zone_change_with_demands(state, catalog, draft, demands)?)
}

fn begin_scan(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    announcement: EventId,
) -> Result<EventId, Error> {
    let TriggerContext::Cascade { ceiling, .. } = entry.trigger_context else {
        return Err(invalid_state("Cascade resolution lost its printed ceiling"));
    };
    let actor = entry.object.controller;
    let start = events::tail(state);
    let mut missed = Vec::new();
    let mut hit = None;
    while let Some(top) = host.top_of_library(state, actor) {
        let card = state.object(top)?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("Cascade top has no definition"))?;
        let matches = eligible(host, definition, ceiling);
        let proposal = ZoneProposal::for_object(state, top, Zone::Exile, None)?;
        let [arrival]: [events::ZoneArrival; 1] = checked_move(
            host,
            state,
            catalog,
            vec![proposal],
            announcement,
            BTreeMap::new(),
        )?
        .try_into()
        .map_err(|_| invalid_state("Cascade must move exactly one library top"))?;
        if arrival.previous != top || arrival.destination != Zone::Exile {
            return Err(invalid_state("Cascade top did not arrive face up in exile"));
        }
        if matches {
            hit = Some(arrival.object);
            break;
        }
        missed.push(arrival.object);
    }
    Ok(host.emit_caused_event(
        state,
        announcement,
        EventKind::Scheduler(SchedulerEvent::CascadeScan {
            stack: entry.id,
            actor,
            start,
            missed,
            hit,
        }),
    )?)
}

fn finish(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scan: EventId,
    cast: bool,
) -> Result<Work, Error> {
    let announcement = entry
        .public_announcement
        .ok_or_else(|| invalid_state("Cascade lost public source"))?;
    let scanned = scan_at(host, state, catalog, announcement, entry.id, scan)
        .ok_or_else(|| invalid_state("Invalid Cascade scan receipt"))?;
    let actor = scanned.actor;
    let mut batch = scanned.missed.to_vec();
    if !cast {
        batch.extend(scanned.hit);
    }
    if !batch.is_empty() {
        let proposals = batch
            .iter()
            .map(|&object| {
                let card = state.object(object)?;
                if card.zone != Zone::Exile || card.owner != actor || card.face_down {
                    return Err(invalid_state(
                        "Cascade cannot bottom a different occurrence",
                    ));
                }
                Ok(ZoneProposal::for_object(
                    state,
                    object,
                    Zone::Library,
                    None,
                )?)
            })
            .collect::<Result<Vec<_>, Error>>()?;
        let demands = batch
            .iter()
            .map(|&object| (object, DepartureDemand::default()))
            .collect();
        let arrivals = checked_move(host, state, catalog, proposals, scan, demands)?;
        if arrivals.len() != batch.len()
            || arrivals.iter().zip(&batch).any(|(arrival, source)| {
                arrival.destination != Zone::Library || arrival.previous != *source
            })
        {
            return Err(invalid_state(
                "Cascade bottom batch changed its selected set",
            ));
        }
        let mut bottom: Vec<_> = arrivals.iter().map(|arrival| arrival.object).collect();
        let top: Vec<_> = bottom.iter().rev().copied().collect();
        for index in (1..bottom.len()).rev() {
            let swap = host.random_below(state, Some("cascade-bottom"), (index + 1) as u64)? as usize;
            bottom.swap(index, swap);
        }
        host.finish_scry(state, actor, top.len(), &top, &[], &bottom)?;
    }
    host.emit_caused_event(
        state,
        scan,
        EventKind::Scheduler(SchedulerEvent::CascadeFinished {
            stack: entry.id,
            actor,
            cast,
        }),
    )?;
    host.finish_resolution_flag(catalog, state, entry, true)
}

fn live_request(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    scan: EventId,
    actor: SeatId,
) -> Result<Option<child_cast::ChildRequest>, Error> {
    let announcement = entry
        .public_announcement
        .ok_or_else(|| invalid_state("Cascade lost its announcement"))?;
    let scanned = scan_at(host, state, catalog, announcement, entry.id, scan)
        .ok_or_else(|| invalid_state("Cascade scan lost its exact parent"))?;
    if !entry.targets_checked || scanned.actor != actor {
        return Err(invalid_state("Cascade choice changed its resolving player"));
    }
    Ok(scanned.hit.map(|source| child_cast::ChildRequest {
        source,
        origin: Zone::Exile,
        limit: scanned.ceiling - 1,
        authority: child_cast::ChildAuthority::Cascade { scan },
    }))
}

pub fn resolve(
    host: &dyn SchedulerFlowsHost,
    catalog: &Catalog,
    state: &mut State,
    entry: &StackEntry,
) -> Result<Work, Error> {
    validate_stack(host, state, catalog, entry)?;
    if entry.targets_checked {
        return Err(invalid_state("Cascade may only scan once"));
    }
    let mut checked = entry.clone();
    checked.targets_checked = true;
    *state
        .scheduler
        .stack
        .last_mut()
        .ok_or_else(|| invalid_state("Cascade trigger disappeared"))? = checked.clone();
    let announcement = checked
        .public_announcement
        .ok_or_else(|| invalid_state("Cascade lacks its announcement"))?;
    let scan = begin_scan(host, state, catalog, &checked, announcement)?;
    let actor = checked.object.controller;
    if let Some(request) = live_request(host, state, catalog, &checked, scan, actor)?
        && child_cast::declare(host, state, catalog, &checked, request)?.is_some()
    {
        return Ok(Work::Issue(
            actor,
            PendingKind::CascadeCast {
                parent: checked.id,
                scan,
            },
        ));
    }
    finish(host, state, catalog, &checked, scan, false)
}

fn pending_parent(state: &State, parent: StackId) -> Result<&StackEntry, Error> {
    stack(state)
        .last()
        .filter(|entry| entry.id == parent && is_program(&entry.object.program))
        .ok_or_else(|| invalid_state("Cascade lost its resolving trigger"))
}

pub fn decision_offers(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    scan: EventId,
    actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    let entry = pending_parent(state, parent)?;
    let request = live_request(host, state, catalog, entry, scan, actor)?
        .ok_or_else(|| invalid_state("Cascade decision has no hit"))?;
    let mut child = child_cast::declare(host, state, catalog, entry, request)?
        .filter(|child| child.actor == actor)
        .ok_or_else(|| invalid_state("Cascade child offer no longer matches"))?
        .offer;
    child.id = OfferId(1);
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
        child,
    ])
}

pub fn payment_quote(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    parent: StackId,
    scan: EventId,
    actor: SeatId,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let entry = pending_parent(state, parent)?;
    let request = live_request(host, state, catalog, entry, scan, actor)?
        .ok_or_else(|| invalid_state("Cascade quote has no hit"))?;
    child_cast::quote_declared(host, state, catalog, entry, request, prefix)
}

pub fn respond(
    host: &dyn SchedulerFlowsHost,
    state: &mut State,
    catalog: &Catalog,
    parent: StackId,
    scan: EventId,
    offer: &Offer,
    selection: &Selection,
    grant: &super::NativeDecisionReceipt,
) -> Result<Work, Error> {
    let entry = pending_parent(state, parent)?.clone();
    let request = live_request(host, state, catalog, &entry, scan, grant.actor())?
        .ok_or_else(|| invalid_state("Cascade reply has no hit"))?;
    let cast = match &offer.action {
        Action::Choose if host.exact_option_id(selection, DECLINE_SLOT)? == "decline" => false,
        Action::Cast { source, .. } if *source == request.source => {
            child_cast::cast_declared(host, state, catalog, &entry, request, selection, grant)?;
            if !child_cast::accepted(state, &entry, grant) {
                return Err(invalid_state("Cascade lost its accepted cast receipt"));
            }
            true
        }
        _ => return Err(invalid_state("Cascade response changed its offered action")),
    };
    finish(host, state, catalog, &entry, scan, cast)
}

pub fn valid_child(
    host: &dyn SchedulerFlowsHost,
    state: &State,
    catalog: &Catalog,
    announcement: EventId,
    parent: StackId,
    actor: SeatId,
    scan: EventId,
    request: child_cast::ChildRequest,
) -> bool {
    scan_at(host, state, catalog, announcement, parent, scan).is_some_and(|scanned| {
        scanned.actor == actor
            && scanned.hit == Some(request.source)
            && scanned.ceiling.checked_sub(1) == Some(request.limit)
    })
}

pub fn validate_history(host: &dyn SchedulerFlowsHost, state: &State, catalog: &Catalog) -> Result<(), Error> {
    let invalid = || invalid_state("Cascade history differs from its exact scan and settlement");
    let mut instances = BTreeMap::<EventId, BTreeSet<u16>>::new();
    for row in events::journal(state) {
        let EventKind::TriggerDiscovered { occurrence } = &row.kind else {
            continue;
        };
        if !is_trigger(occurrence) {
            continue;
        }
        validate_trigger(host, state, catalog, occurrence)?;
        let TriggerContext::Cascade { event, ordinal, .. } = occurrence.context else {
            return Err(invalid());
        };
        if !instances.entry(event).or_default().insert(ordinal) {
            return Err(invalid());
        }
    }
    for row in events::journal(state) {
        if matches!(
            row.kind,
            EventKind::Scheduler(SchedulerEvent::CascadeGrantsLocked { .. })
        ) {
            let event = row.cause.ok_or_else(invalid)?;
            let facts = actual_cast(host, state, catalog, event).ok_or_else(invalid)?;
            let (granted, lock) = grants::count(host, state, catalog, event, facts.actor, facts.ceiling)?;
            if lock != Some(row.id) || granted == 0 {
                return Err(invalid());
            }
            instances.entry(event).or_default();
        }
    }
    for (event, ordinals) in instances {
        let facts = actual_cast(host, state, catalog, event).ok_or_else(invalid)?;
        let (granted, _) = grants::count(host, state, catalog, event, facts.actor, facts.ceiling)?;
        if ordinals.len() != facts.count + granted {
            return Err(invalid());
        }
    }
    let mut scans = BTreeSet::new();
    let mut completions = BTreeSet::new();
    for row in events::journal(state) {
        match row.kind {
            EventKind::Scheduler(SchedulerEvent::CascadeScan { stack, .. }) => {
                let parent = row.cause.ok_or_else(invalid)?;
                scan_at(host, state, catalog, parent, stack, row.id).ok_or_else(invalid)?;
                if !scans.insert(row.id) {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::CascadeFinished { stack, actor, cast }) => {
                let scan = row.cause.ok_or_else(invalid)?;
                let announcement = events::event_at(state, scan)
                    .and_then(|row| row.cause)
                    .ok_or_else(invalid)?;
                let scanned =
                    scan_at(host, state, catalog, announcement, stack, scan).ok_or_else(invalid)?;
                if !scans.contains(&scan) || !completions.insert(scan) || actor != scanned.actor {
                    return Err(invalid());
                }
                let child = events::events_after(state, scan).iter().take_while(|prior| prior.id < row.id).any(|prior|
                    matches!(&prior.kind, EventKind::Scheduler(SchedulerEvent::ResolutionCastCommitted { quote, .. })
                        if quote.parent_id() == stack));
                if cast != child || (cast && scanned.hit.is_none()) {
                    return Err(invalid());
                }
                let finished_time = events::event_time(state, row.id).ok_or_else(invalid)?;
                let mut terminal = events::events_after(state, row.id).iter()
                    .take_while(|later| events::event_time(state, later.id) == Some(finished_time))
                    .filter(|later| matches!(later.kind,
                        EventKind::Scheduler(SchedulerEvent::StackResolved { stack: completed }) if completed == stack));
                if terminal.next().is_none() || terminal.next().is_some() {
                    return Err(invalid());
                }
                for object in scanned
                    .missed
                    .iter()
                    .copied()
                    .chain(scanned.hit.filter(|_| !cast))
                {
                    let departure = events::departure(state, object).ok_or_else(invalid)?;
                    if departure.before.owner != actor
                        || departure.before.origin != Zone::Exile
                        || departure.destination != Zone::Library
                        || departure.event >= row.id
                        || !events::event_at(state, departure.event)
                            .is_some_and(|movement| movement.cause == Some(scan))
                    {
                        return Err(invalid());
                    }
                }
            }
            _ => {}
        }
    }
    let waiting = match state
        .scheduler
        .pending
        .as_ref()
        .map(|pending| &pending.kind)
    {
        Some(PendingKind::CascadeCast { scan, .. }) => Some(*scan),
        _ => None,
    };
    if !scans.difference(&completions).copied().eq(waiting) {
        return Err(invalid());
    }
    Ok(())
}
