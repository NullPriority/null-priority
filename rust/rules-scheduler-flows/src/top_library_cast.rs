//! Closed look/reveal cohorts that authorize immediate, individually declared child casts.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::top_library_cast::{Window};

mod election;
mod exile;

use super::{
    NativeDecisionReceipt, PendingKind, SchedulerEvent, StackEntry, StackKind,
    child_cast::{self, ChildAuthority, ChildRequest},
    invalid_state, stack, turn,
};
use crate::game::artifacts::{Catalog, Operation, instruction::TopLibraryCast};
use crate::game::events::{self, EventId, EventKind, ExileFace};
use crate::game::state::{FaceState, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Action, ChoiceSlot, ChoiceValue, Error, Offer, OfferId, Selection, Target};
use crate::host::{PaymentQuote, SchedulerFlowsHost, Work};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

const REVEAL: u32 = 1;
const BOTTOM: &str = "top_library_bottom";


pub fn plan(catalog: &Catalog, entry: &StackEntry) -> Option<TopLibraryCast> {
    let ability = catalog.ability(entry.object.program.ability.as_deref()?)?;
    let [Operation::CastFromTopLibrary { plan }] = ability.instructions.as_slice() else {
        return None;
    };
    (entry.instruction == 0 && plan.matches_ability(ability)).then_some(*plan)
}

pub fn is_ripple(catalog: &Catalog, entry: &StackEntry) -> bool {
    plan(catalog, entry) == Some(TopLibraryCast::RevealFourSharedName)
}

fn ripple_cast_name<'a>(
    host: &dyn SchedulerFlowsHost,
    state: &'a State,
    catalog: &Catalog,
    mut placed: &'a events::Event,
    source: ObjectRef,
    program: &super::ProgramRef,
) -> Option<&'a str> {
    loop {
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack, controller, disclosure: Some(info),
        }) = &placed.kind else { return None; };
        if info.source != source || &info.program != program || !info.declared_modes.is_empty()
            || info.basis != super::StackDisclosureBasis::PublicSource
        {
            return None;
        }
        if let Some(cause) = placed.cause {
            let row = events::event_at(state, cause)?;
            let EventKind::SpellCast {
                source: actual, seat, ability, facts: Some(facts), ..
            } = &row.kind else { return None; };
            if *actual != source || seat != controller || facts.reference != source
                || facts.controller != *seat || facts.name.is_empty()
                || !catalog.card_for_ability(ability).is_some_and(|card| card.id == program.card)
            {
                return None;
            }
            let mut declarations = events::events_after(state, cause).iter()
                .take_while(|event| event.id < placed.id)
                .filter_map(|event| match &event.kind {
                    EventKind::Scheduler(SchedulerEvent::TriggerDeclared {
                        stack: declared, controller: actor, occurrence, modes, targets,
                        target_groups, damage_shares,
                    }) if declared == stack && actor == controller && event.cause == Some(cause)
                        && occurrence.cause == cause && modes.is_empty() && targets.is_empty()
                        && target_groups.is_empty() && damage_shares.is_empty() =>
                            Some((event.id, occurrence)),
                    _ => None,
                });
            let (declared, receipt) = declarations.next()?;
            let discovery = events::event_at(state, receipt.discovery?)?;
            let EventKind::TriggerDiscovered { occurrence } = &discovery.kind else { return None; };
            if declarations.next().is_some() || discovery.id >= declared
                || discovery.cause != Some(cause) || occurrence.cause != cause
                || receipt.id != occurrence.id || receipt.discovery != occurrence.discovery
                || occurrence.source != Some(source) || occurrence.controller != *controller
                || occurrence.card != program.card || program.ability.as_ref() != Some(&occurrence.ability)
                || occurrence.context != (events::TriggerContext::Cast { spell: source, caster: *seat })
                || host.validate_trigger_receipt(state, catalog, occurrence).is_err()
            {
                return None;
            }
            return Some(facts.name.as_str());
        }
        placed = host.dungeon_disclosure_copy_predecessor(state, catalog, *stack, *controller, Some(placed.id))?;
    }
}

pub fn disclosed_ripple_copy(
    host: &dyn SchedulerFlowsHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef,
) -> bool {
    entry.is_copy && entry.object.kind == StackKind::TriggeredAbility
        && entry.object.source == Some(source) && is_ripple(catalog, entry)
        && host.dungeon_disclosure_copy_predecessor(
            state, catalog, entry.id, entry.object.controller, entry.public_announcement,
        ).and_then(|original| ripple_cast_name(host, state, catalog, original, source, &entry.object.program))
            .is_some()
}

struct Bounds {
    plan: TopLibraryCast,
    actor: SeatId,
    count: usize,
    limit: u32,
    name: Option<String>,
    supplier: Option<SeatId>,
}

fn bounds(host: &dyn SchedulerFlowsHost, state: &State, catalog: &Catalog, parent: StackId, announcement: EventId)
    -> Result<Bounds, Error>
{
    let invalid = || invalid_state("Top-library cast lost its exact parent announcement");
    let mut row = events::event_at(state, announcement).ok_or_else(invalid)?;
    let EventKind::Scheduler(SchedulerEvent::StackAdded {
        stack: actual, controller: actor, disclosure: Some(info),
    }) = &row.kind else { return Err(invalid()) };
    let ability_id = info.program.ability.as_deref().ok_or_else(invalid)?;
    let ability = catalog.ability(ability_id).ok_or_else(invalid)?;
    let [Operation::CastFromTopLibrary { plan }] = ability.instructions.as_slice()
        else { return Err(invalid()) };
    if *actual != parent || catalog.schema_version() != 6 || !plan.matches_ability(ability)
        || !catalog.card_for_ability(ability_id).is_some_and(|card| card.id == info.program.card)
    {
        return Err(invalid());
    }
    let actor = *actor;
    if *plan == TopLibraryCast::RevealFourSharedName {
        let name = ripple_cast_name(host, state, catalog, row, info.source, &info.program).ok_or_else(invalid)?;
        return Ok(Bounds { plan: *plan, actor, count: 4, limit: u32::MAX,
            name: Some(name.to_owned()), supplier: None });
    }
    if plan.uses_exile() && *plan != TopLibraryCast::ExileFirstOpposingCasterTop {
        return Ok(Bounds { plan: *plan, actor, count: state.players().len().max(1),
            limit: u32::MAX, name: None,
            supplier: (*plan == TopLibraryCast::ExileOwnUntilNonland).then_some(actor),
        });
    }
    if *plan == TopLibraryCast::LookSixAfterEnergy {
        return Ok(Bounds { plan: *plan, actor, count: 6, limit: u32::MAX, name: None, supplier: None });
    }

    // A copied trigger uses the copier's library and retains the original cast's facts.
    loop {
        let EventKind::Scheduler(SchedulerEvent::StackAdded {
            stack: current, controller, disclosure: Some(placed),
        }) = &row.kind else { return Err(invalid()); };
        if placed.source != info.source || placed.program != info.program { return Err(invalid()); }
        if let Some(cause) = row.cause {
            let Some(EventKind::SpellCast { source, seat, origin, facts: Some(facts), .. }) =
                events::event_at(state, cause).map(|event| &event.kind)
                else { return Err(invalid()); };
            if facts.reference != *source {
                return Err(invalid());
            }
            if *plan == TopLibraryCast::ExileFirstOpposingCasterTop {
                let turn = events::event_time(state, cause).ok_or_else(invalid)?.turn_sequence;
                if seat == controller || events::journal(state).iter().take_while(|event| event.id < cause)
                    .any(|event| matches!(&event.kind, EventKind::SpellCast { seat: prior, .. } if prior == seat)
                        && events::event_time(state, event.id).is_some_and(|stamp| stamp.turn_sequence == turn))
                {
                    return Err(invalid());
                }
                return Ok(Bounds { plan: *plan, actor, count: 1, limit: u32::MAX,
                    name: None, supplier: Some(*seat) });
            }
            if seat != controller { return Err(invalid()); }
            return match plan {
                TopLibraryCast::RevealAtHandCastManaValue if *origin == Zone::Hand => {
                    let limit = facts.mana_value.ok_or_else(invalid)?;
                    Ok(Bounds { plan: *plan, actor, count: limit as usize, limit, name: None, supplier: None })
                }
                _ => Err(invalid()),
            };
        }
        row = host.dungeon_disclosure_copy_predecessor(state, catalog, *current, *controller, Some(row.id))
            .ok_or_else(invalid)?;
    }
}

struct Exposure<'a> {
    bounds: Bounds,
    domain: &'a [ExileFace],
}

fn read_exposure<'a>(
    host: &dyn SchedulerFlowsHost,
    state: &'a State, catalog: &Catalog, parent: StackId, announcement: EventId, exposure: EventId,
) -> Result<Exposure<'a>, Error> {
    let invalid = || invalid_state("Top-library cast exposure differs from its resolving program");
    let bounds = bounds(host, state, catalog, parent, announcement)?;
    let row = events::event_at(state, exposure).ok_or_else(invalid)?;
    let EventKind::Scheduler(SchedulerEvent::TopLibraryCastOpened {
        parent: actual, actor, plan, domain,
    }) = &row.kind else { return Err(invalid()); };
    if row.cause != Some(announcement) || *actual != parent || *actor != bounds.actor
        || *plan != bounds.plan || domain.is_empty() || domain.len() > bounds.count
        || domain.iter().map(|face| face.object).collect::<BTreeSet<_>>().len() != domain.len()
        || domain.iter().any(|face| !host.recognized_incarnation(state, face.object)
            || host.retained_object_definition(state, face.object.id) != Some(face.definition.as_str()))
    {
        return Err(invalid());
    }
    let mut public_reveals = events::events_after(state, exposure).iter().filter_map(|event|
        match &event.kind {
            EventKind::SelectedLibraryRevealed { owner, contents } if event.cause == Some(exposure) =>
                Some((*owner, contents.as_slice())),
            _ => None,
        });
    if bounds.plan.uses_exile() {
        if public_reveals.next().is_some()
            || exile::actual_hits(state, catalog, &bounds, announcement, Some(exposure))? != *domain
        {
            return Err(invalid());
        }
    } else if bounds.plan == TopLibraryCast::LookSixAfterEnergy {
        if public_reveals.next().is_some() { return Err(invalid()); }
    } else if public_reveals.next() != Some((bounds.actor, domain.as_slice())) || public_reveals.next().is_some() {
        return Err(invalid());
    }
    Ok(Exposure { bounds, domain })
}

pub fn quota(state: &State, exposure: EventId) -> Option<usize> {
    match &events::event_at(state, exposure)?.kind {
        EventKind::Scheduler(SchedulerEvent::TopLibraryCastOpened { plan, domain, .. }) =>
            Some(plan.quota(domain.len())),
        _ => None,
    }
}

pub fn child_is_available(state: &State, exposure: EventId, source: ObjectRef) -> bool {
    quota(state, exposure).is_some_and(|q| child_cast::exposed_children(state, exposure, None).count() < q)
        && !child_cast::exposed_children(state, exposure, None).any(|spent| spent == source)
}

pub fn valid_child(
    host: &dyn SchedulerFlowsHost,
    state: &State, catalog: &Catalog, parent: StackId, announcement: EventId, controller: SeatId,
    exposure: EventId, request: ChildRequest, face: FaceState,
) -> bool {
    let Ok(window) = read_exposure(host, state, catalog, parent, announcement, exposure) else {
        return false;
    };
    request.limit == window.bounds.limit && window.bounds.actor == controller
        && request.origin == (if window.bounds.plan.uses_exile() { Zone::Exile } else { Zone::Library })
        && election::cast_allowed(state, exposure, &window, request.source, None)
        && window.domain.iter().find(|entry| entry.object == request.source)
            .and_then(|entry| catalog.card(&entry.definition)).is_some_and(|definition| {
                window.bounds.name.as_ref().is_none_or(|name| *name == definition.name)
                    && host.resolution_spell_faces(definition).iter().any(|(chosen, _, _)| *chosen == face)
            })
}

fn exact_parent<'a>(host: &dyn SchedulerFlowsHost, state: &'a State, catalog: &Catalog, window: &Window, actor: SeatId)
    -> Result<&'a StackEntry, Error>
{
    let entry = stack(state).iter().find(|entry| entry.id == window.parent)
        .ok_or_else(|| invalid_state("Top-library cast parent left the stack"))?;
    if actor != entry.object.controller || entry.public_announcement != Some(window.announcement)
        || !entry.targets_checked || turn(state).priority.is_some() || !state.scheduler.passes.is_empty()
        || !entry.reflexive_body.is_empty() || entry.previous_effect_result.is_some()
        || !matches!(entry.object.kind, StackKind::TriggeredAbility | StackKind::ActivatedAbility)
        || plan(catalog, entry).is_none()
        || stack(state).iter().filter(|item| item.targets_checked).count() != 1
        || match window.exposure {
            Some(exposure) => !child_cast::holds_cohort_suffix(state, entry, exposure)
                || sealed_close(state, window.parent, exposure, exposure).is_some(),
            None => stack(state).last() != Some(entry)
                || !plan(catalog, entry).is_some_and(|plan|
                    plan == TopLibraryCast::RevealFourSharedName || plan.uses_exile() && window.exiling.is_some()),
        }
    {
        return Err(invalid_state("Top-library cast changed its resolving stack window"));
    }
    host.validate_public_announcement(catalog, state, entry)?;
    Ok(entry)
}

fn remainder(host: &dyn SchedulerFlowsHost, state: &State, exposure: EventId, opened: &Exposure<'_>) -> Result<Vec<ObjectRef>, Error> {
    let spent = child_cast::exposed_children(state, exposure, None).collect::<BTreeSet<_>>();
    let remainder = opened.domain.iter().map(|face| face.object)
        .filter(|card| !spent.contains(card)).collect::<Vec<_>>();
    if opened.bounds.plan.uses_exile() {
        return Ok(remainder.into_iter().filter(|object| state.object(*object)
            .is_ok_and(|card| card.zone == Zone::Exile && !card.face_down)).collect());
    }
    let actor = opened.bounds.actor;
    let original_size = state.objects_in(actor, Zone::Library).len().saturating_add(spent.len());
    if opened.domain.len() != original_size.min(opened.bounds.count)
        || host.scry_candidates(state, actor, remainder.len())? != remainder
        || remainder.iter().any(|card| !host.library_known_to(state, actor, *card))
    {
        return Err(invalid_state("Top-library cast changed its exact remaining prefix"));
    }
    Ok(remainder)
}

fn request(source: ObjectRef, exposure: EventId, face: FaceState, bounds: &Bounds) -> ChildRequest {
    let origin = if bounds.plan.uses_exile() { Zone::Exile } else { Zone::Library };
    ChildRequest { source, origin, limit: bounds.limit,
        authority: ChildAuthority::TopLibrary { exposure, face } }
}

fn end_offer(ordered: bool, remaining: &[ObjectRef]) -> Offer {
    let choices = if ordered && remaining.len() > 1 {
        let count = remaining.len() as u16;
        vec![ChoiceSlot { id: BOTTOM.into(), min: count, max: count,
            options: remaining.iter().map(|&object| ChoiceValue::Target {
                target: Target::Object { object },
            }).collect() }]
    } else {
        Vec::new()
    };
    Offer { id: OfferId(0), action: Action::Choose, choices }
}

pub fn offers(
    host: &dyn SchedulerFlowsHost,
    state: &State, catalog: &Catalog, window: &Window, actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    if let Some(exiling) = &window.exiling {
        return exile::replacement_offers(host, state, catalog, window, exiling, actor);
    }
    if let Some(exposure) = window.exposure
        && let Some(ballot) = election::ballot(host, state, catalog, window, exposure)?
    {
        return election::offers(ballot, actor);
    }
    let entry = exact_parent(host, state, catalog, window, actor)?;
    let Some(exposure) = window.exposure else {
        return Ok(vec![end_offer(false, &[]), Offer {
            id: OfferId(REVEAL), action: Action::Choose,
            choices: vec![ChoiceSlot { id: "top_library_reveal".into(), min: 1, max: 1,
                options: vec![ChoiceValue::Option { id: "reveal".into() }] }],
        }]);
    };
    let opened = read_exposure(host, state, catalog, window.parent, window.announcement, exposure)?;
    let remaining = remainder(host, state, exposure, &opened)?;
    let mut out = vec![end_offer(opened.bounds.plan == TopLibraryCast::RevealFourSharedName, &remaining)];
    for source in remaining {
        if !child_is_available(state, exposure, source)
            || !election::cast_allowed(state, exposure, &opened, source, None)
        {
            continue;
        }
        let card = catalog.card(&state.object(source)?.definition)
            .ok_or_else(|| invalid_state("Top-library cast candidate lost its definition"))?;
        if opened.bounds.name.as_ref().is_some_and(|name| *name != card.name) {
            continue;
        }
        for (face, _, _) in host.resolution_spell_faces(card) {
            if let Some(mut candidate) = child_cast::declare(
                host, state, catalog, entry, request(source, exposure, face, &opened.bounds),
            )? {
                candidate.offer.id = OfferId(u32::try_from(out.len())
                    .map_err(|_| invalid_state("Too many library cast offers"))?);
                out.push(candidate.offer);
            }
        }
    }
    Ok(out)
}

fn cast_request(
    host: &dyn SchedulerFlowsHost,
    state: &State, catalog: &Catalog, window: &Window, offer: &Offer,
) -> Result<ChildRequest, Error> {
    let (Some(exposure), Action::Cast { source, ability }) = (window.exposure, &offer.action)
        else { return Err(invalid_state("Top-library quote requires an exact spell face")); };
    let opened = read_exposure(host, state, catalog, window.parent, window.announcement, exposure)?;
    let card = catalog.card(&state.object(*source)?.definition)
        .ok_or_else(|| invalid_state("Top-library cast candidate lost its definition"))?;
    let face = host.resolution_spell_faces(card).into_iter()
        .find_map(|(face, spell, _)| (spell.id == *ability).then_some(face))
        .ok_or_else(|| invalid_state("Top-library cast lost its exact face"))?;
    Ok(request(*source, exposure, face, &opened.bounds))
}

pub fn quote_payment(
    host: &dyn SchedulerFlowsHost,
    state: &State, catalog: &Catalog, window: &Window, offer: &Offer, prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    let actor = bounds(host, state, catalog, window.parent, window.announcement)?.actor;
    if !offers(host, state, catalog, window, actor)?.contains(offer) {
        return Err(invalid_state("Top-library quote has no available offer"));
    }
    child_cast::quote_declared(host, state, catalog, exact_parent(host, state, catalog, window, actor)?,
        cast_request(host, state, catalog, window, offer)?, prefix)
}

pub fn begin(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: TopLibraryCast,
) -> Result<Work, Error> {
    let announcement = entry.public_announcement
        .ok_or_else(|| invalid_state("Top-library cast requires a committed announcement"))?;
    let window = Window { parent: entry.id, announcement, exposure: None, exiling: None };
    let actor = entry.object.controller;
    if !host.uses_native_prepayment_placement(state) || !events::has_event_time(state)
        || bounds(host, state, catalog, entry.id, announcement)?.plan != plan
    {
        return Err(invalid_state("Top-library cast requires native paid placements"));
    }
    if plan.uses_exile() {
        return exile::begin(host, state, catalog, entry, window);
    }
    if plan == TopLibraryCast::RevealFourSharedName {
        exact_parent(host, state, catalog, &window, actor)?;
        return Ok(Work::Issue(actor, PendingKind::TopLibraryCast(Box::new(window))));
    }
    expose(host, state, catalog, entry, window)
}

fn expose(host: &dyn SchedulerFlowsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, mut window: Window) -> Result<Work, Error> {
    let bounds = bounds(host, state, catalog, window.parent, window.announcement)?;
    let actor = bounds.actor;
    let candidates = host.scry_candidates(state, actor, bounds.count)?;
    if candidates.is_empty() {
        return host.finish_resolution_flag(catalog, state, entry, true);
    }
    host.begin_scry_knowledge(state, actor, bounds.count, &candidates)?;
    let domain = candidates.iter().map(|&object| Ok(ExileFace {
        object, definition: state.object(object)?.definition.clone(),
    })).collect::<Result<Vec<_>, Error>>()?;
    let exposure = host.emit_caused_event(state, window.announcement, EventKind::Scheduler(
        SchedulerEvent::TopLibraryCastOpened { parent: window.parent, actor, plan: bounds.plan, domain },
    ))?;
    if bounds.plan != TopLibraryCast::LookSixAfterEnergy {
        host.publish_selected_library_reveal(state, exposure, actor, &candidates)?;
    }
    window.exposure = Some(exposure);
    issue_or_close(host, state, catalog, entry, window, actor)
}

fn issue_or_close(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, window: Window, actor: SeatId,
) -> Result<Work, Error>
{
    if let Some(exposure) = window.exposure
        && let Some(ballot) = election::ballot(host, state, catalog, &window, exposure)?
    {
        return Ok(Work::Issue(ballot.actor, PendingKind::TopLibraryCast(Box::new(window))));
    }
    let offered = offers(host, state, catalog, &window, actor)?;
    if offered.len() == 1 && offered[0].choices.is_empty() {
        close(host, state, catalog, entry, window, &Selection { choices: Vec::new() })
    } else {
        Ok(Work::Issue(actor, PendingKind::TopLibraryCast(Box::new(window))))
    }
}

fn close(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, window: Window, selection: &Selection,
) -> Result<Work, Error> {
    let Some(exposure) = window.exposure else {
        return host.finish_resolution_flag(catalog, state, entry, true);
    };
    let opened = read_exposure(host, state, catalog, window.parent, window.announcement, exposure)?;
    let remaining = remainder(host, state, exposure, &opened)?;
    let actor = opened.bounds.actor;
    if opened.bounds.plan.uses_exile() {
        return seal(host, state, catalog, entry, window.parent, exposure);
    }
    let ordered = opened.bounds.plan == TopLibraryCast::RevealFourSharedName;
    let mut bottom = if ordered && remaining.len() > 1 {
        host.reveal_until_decode_remainder_order(BOTTOM, selection, &remaining)?
    } else {
        remaining.clone()
    };
    if !ordered {
        let stream = format!("top_library_cast:{}", exposure.0);
        for index in (1..bottom.len()).rev() {
            let other = host.random_below(state, Some(&stream), (index + 1) as u64)? as usize;
            bottom.swap(index, other);
        }
    }
    host.finish_scry(state, actor, remaining.len(), &remaining, &[], &bottom)?;
    if !ordered {
        host.forget_random_bottom(state, actor, &bottom);
    }
    seal(host, state, catalog, entry, window.parent, exposure)
}

fn seal(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, parent: StackId, exposure: EventId,
) -> Result<Work, Error>
{
    host.emit_caused_event(state, exposure,
        EventKind::Scheduler(SchedulerEvent::TopLibraryCastClosed { parent }))?;
    host.finish_resolution_flag(catalog, state, entry, true)
}

pub fn respond(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, window: Window, offer: &Offer,
    selection: &Selection, grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    let actor = grant.actor();
    if window.exiling.is_some() {
        return exile::respond_replacement(host, state, catalog, window, offer, selection, grant);
    }
    if let Some(exposure) = window.exposure
        && let Some(ballot) = election::ballot(host, state, catalog, &window, exposure)?
    {
        return election::respond(host, state, catalog, window, exposure, ballot, offer, selection, grant);
    }
    let entry = exact_parent(host, state, catalog, &window, actor)?.clone();
    if !offers(host, state, catalog, &window, actor)?.contains(offer)
        || !grant.matches_child_action(&offer.action)
    {
        return Err(invalid_state("Top-library reply differs from the accepted choice"));
    }
    match (&offer.action, window.exposure) {
        (Action::Choose, None) if offer.id == OfferId(REVEAL) => expose(host, state, catalog, &entry, window),
        (Action::Choose, _) => close(host, state, catalog, &entry, window, selection),
        (Action::Cast { .. }, Some(_)) => {
            let request = cast_request(host, state, catalog, &window, offer)?;
            child_cast::cast_declared(host, state, catalog, &entry, request, selection, grant)?;
            issue_or_close(host, state, catalog, &entry, window, actor)
        }
        _ => Err(invalid_state("Invalid action in top-library cast window")),
    }
}

pub fn pending_parent(state: &State, exposure: EventId, parent: StackId) -> bool {
    state.scheduler.pending.as_ref().is_some_and(|pending|
        matches!(&pending.kind, PendingKind::TopLibraryCast(window)
            if window.parent == parent && window.exposure == Some(exposure)))
}

pub fn sealed_close(state: &State, parent: StackId, exposure: EventId, after: EventId) -> Option<EventId> {
    let mut closures = events::events_after(state, after).iter().filter(|row|
        row.cause == Some(exposure) && matches!(&row.kind, EventKind::Scheduler(
            SchedulerEvent::TopLibraryCastClosed { parent: actual }) if *actual == parent));
    let close = closures.next()?.id;
    closures.next().is_none().then_some(close)
}

pub fn validate_history(host: &dyn SchedulerFlowsHost, state: &State, catalog: &Catalog) -> Result<(), Error> {
    let mut opened_parents = BTreeSet::new();
    let invalid = || invalid_state("Saved top-library cast cohort has no exact opening or closure");
    for row in events::journal(state) {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TopLibraryCastOpened { parent, .. }) => {
                let announcement = row.cause.ok_or_else(invalid)?;
                let opened = read_exposure(host, state, catalog, *parent, announcement, row.id)?;
                election::validate_history(state, row.id, &opened,
                    sealed_close(state, *parent, row.id, row.id))?;
                if !opened_parents.insert(*parent)
                    || sealed_close(state, *parent, row.id, row.id).is_none()
                        && !pending_parent(state, row.id, *parent)
                {
                    return Err(invalid());
                }
            }
            EventKind::Scheduler(SchedulerEvent::TopLibraryCastClosed { parent }) => {
                let exposure = row.cause.ok_or_else(invalid)?;
                if !matches!(events::event_at(state, exposure).map(|event| &event.kind),
                    Some(EventKind::Scheduler(SchedulerEvent::TopLibraryCastOpened {parent: actual, ..}))
                        if actual == parent)
                    || sealed_close(state, *parent, exposure, exposure) != Some(row.id)
                    || !events::events_after(state, row.id).iter().any(|event|
                        matches!(&event.kind, EventKind::Scheduler(SchedulerEvent::StackResolved { stack })
                            if stack == parent))
                {
                    return Err(invalid());
                }
            }
            _ => {}
        }
    }
    Ok(())
}

pub fn historical_election_allows(state: &State, exposure: EventId, source: ObjectRef, at: EventId) -> bool {
    election::historical_cast_allowed(state, exposure, source, at)
}
