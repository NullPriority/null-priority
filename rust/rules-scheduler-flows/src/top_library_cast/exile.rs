//! Face-up library scans and their exact resolving spell cohort.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::scheduler::top_library_cast::exile::{Exiling};

use super::{
    Bounds, Catalog, Error, EventId, EventKind, ExileFace, NativeDecisionReceipt, ObjectRef,
    Offer, OfferId, PendingKind, SchedulerEvent, SeatId, Selection, StackEntry, State,
    TopLibraryCast, Window, Work, Zone, bounds, events, exact_parent, invalid_state,
    issue_or_close,
};
use crate::game::artifacts::CardType;
use crate::game::events::{ZoneContinuation, ZoneOptions, ZoneProposal};
use crate::game::scheduler::{apnap_order, entry};
use crate::host::{DepartureDemand, SchedulerFlowsHost, ZoneProgress};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;


fn stops_at_nonland(plan: TopLibraryCast) -> bool {
    matches!(plan, TopLibraryCast::ExileOwnUntilNonland | TopLibraryCast::ExileEachUntilNonland
        | TopLibraryCast::ExileEachUntilNonlandWithElection)
}

fn initial_owners(state: &State, bounds: &Bounds) -> Vec<SeatId> {
    apnap_order(state).into_iter().filter(|seat|
        bounds.supplier.is_none_or(|supplier| supplier == *seat)).collect()
}

fn proposals(host: &dyn SchedulerFlowsHost, state: &State, catalog: &Catalog, plan: TopLibraryCast, owners: &[SeatId])
    -> Result<Vec<ZoneProposal>, Error>
{
    let mut proposals = Vec::new();
    for &owner in owners {
        for source in host.library_objects(state, owner)? {
            let definition = catalog.card(&state.object(source)?.definition)
                .ok_or_else(|| invalid_state("Library scan lost a card definition"))?;
            proposals.push(ZoneProposal::for_object(state, source, Zone::Exile, None)?);
            if !stops_at_nonland(plan) || !definition.has_type(CardType::Land) {
                break;
            }
        }
    }
    Ok(proposals)
}

fn zone_options(announcement: EventId) -> ZoneOptions {
    ZoneOptions { cause: Some(announcement), ..ZoneOptions::default() }
}

pub fn actual_hits(
    state: &State, catalog: &Catalog, bounds: &Bounds, announcement: EventId, before: Option<EventId>,
) -> Result<Vec<ExileFace>, Error> {
    let mut found = BTreeSet::new();
    let mut hits = Vec::new();
    for row in events::events_after(state, announcement).iter()
        .take_while(|row| before.is_none_or(|end| row.id < end))
        .filter(|row| row.cause == Some(announcement))
    {
        let EventKind::ZoneChanged { origin: Zone::Library, destination: Zone::Exile,
            to: Some(object), .. } = &row.kind else { continue };
        let prior = ObjectRef { id: object.id, incarnation: object.incarnation.checked_sub(1)
            .ok_or_else(|| invalid_state("Library exile has no prior occurrence"))? };
        let receipt = events::departure(state, prior).filter(|receipt|
            receipt.before.origin == Zone::Library && receipt.destination == Zone::Exile
                && receipt.arrival == *object && receipt.event == row.id)
            .ok_or_else(|| invalid_state("Library exile lost its committed departure receipt"))?;
        if bounds.supplier.is_some_and(|supplier| supplier != receipt.before.owner) {
            return Err(invalid_state("Library exile changed its supplier"));
        }
        let card = catalog.card(&receipt.before.definition)
            .ok_or_else(|| invalid_state("Exiled object lost its definition"))?;
        if !card.has_type(CardType::Land) {
            if !found.insert(receipt.before.owner) {
                return Err(invalid_state("Library scan admitted two hits from one owner"));
            }
            hits.push(ExileFace { object: *object, definition: card.id.clone() });
        }
    }
    Ok(hits)
}

pub fn begin(host: &dyn SchedulerFlowsHost, state: &mut State, catalog: &Catalog, parent: &StackEntry, window: Window)
    -> Result<Work, Error>
{
    let bounds = bounds(host, state, catalog, window.parent, window.announcement)?;
    let owners = initial_owners(state, &bounds);
    prepare(host, state, catalog, parent, window, &bounds, owners)
}

fn prepare(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, parent: &StackEntry, window: Window, bounds: &Bounds,
    owners: Vec<SeatId>,
) -> Result<Work, Error> {
    let moves = proposals(host, state, catalog, bounds.plan, &owners)?;
    if moves.is_empty() {
        return expose(host, state, catalog, parent, window, bounds);
    }
    let zone = host.prepare_zone_with_options(
        state, catalog, moves.clone(), zone_options(window.announcement),
    )?;
    settle(host, state, catalog, parent, window, bounds, owners, moves, zone)
}

fn settle(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, parent: &StackEntry, mut window: Window, bounds: &Bounds,
    mut owners: Vec<SeatId>, moves: Vec<ZoneProposal>, zone: ZoneProgress,
) -> Result<Work, Error> {
    match zone {
        ZoneProgress::Awaiting(zone) => {
            let actor = zone.choice().actor;
            window.exiling = Some(Exiling { owners, zone });
            Ok(Work::Issue(actor, PendingKind::TopLibraryCast(Box::new(window))))
        }
        ZoneProgress::Complete(draft) => {
            let demand = moves.iter().map(|proposal| (proposal.object, DepartureDemand::default())).collect();
            let arrivals = host.commit_zone_change_with_demands(state, catalog, draft, demand)?;
            window.exiling = None;
            if stops_at_nonland(bounds.plan) {
                let mut moved = BTreeSet::new();
                let mut hit = BTreeSet::new();
                for arrival in &arrivals {
                    let prior = &arrival.departure;
                    moved.insert(prior.owner);
                    let card = catalog.card(&prior.definition)
                        .ok_or_else(|| invalid_state("Exile scan lost its moved card"))?;
                    if arrival.destination == Zone::Exile && !card.has_type(CardType::Land) {
                        hit.insert(prior.owner);
                    }
                }
                owners.retain(|owner| moved.contains(owner) && !hit.contains(owner)
                    && host.top_of_library(state, *owner).is_some());
                if !owners.is_empty() {
                    return prepare(host, state, catalog, parent, window, bounds, owners);
                }
            }
            expose(host, state, catalog, parent, window, bounds)
        }
    }
}

fn expose(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, parent: &StackEntry, mut window: Window, bounds: &Bounds,
) -> Result<Work, Error> {
    let domain = actual_hits(state, catalog, bounds, window.announcement, None)?;
    if domain.is_empty() {
        return host.finish_resolution_flag(catalog, state, parent, true);
    }
    let exposure = host.emit_caused_event(state, window.announcement, EventKind::Scheduler(
        SchedulerEvent::TopLibraryCastOpened { parent: window.parent, actor: bounds.actor,
            plan: bounds.plan, domain },
    ))?;
    window.exposure = Some(exposure);
    super::election::auto_assign_opponent(host, state, exposure, bounds)?;
    issue_or_close(host, state, catalog, parent, window, bounds.actor)
}

pub fn replacement_offers(
    host: &dyn SchedulerFlowsHost,
    state: &State, catalog: &Catalog, window: &Window, exiling: &Exiling, actor: SeatId,
) -> Result<Vec<Offer>, Error> {
    let bounds = bounds(host, state, catalog, window.parent, window.announcement)?;
    exact_parent(host, state, catalog, window, bounds.actor)?;
    let allowed = initial_owners(state, &bounds);
    let previous = actual_hits(state, catalog, &bounds, window.announcement, None)?;
    if actor != exiling.zone.choice().actor || window.exposure.is_some()
        || exiling.owners.is_empty()
        || exiling.owners.iter().any(|owner| !allowed.contains(owner)
            || previous.iter().any(|face| host.retained_object_owner(state, face.object.id) == Some(*owner)))
        || exiling.zone.options() != &zone_options(window.announcement)
        || exiling.zone.proposals() != proposals(host, state, catalog, bounds.plan, &exiling.owners)?
    {
        return Err(invalid_state("Library exile replacement changed its exact batch"));
    }
    host.validate_zone_continuation(state, catalog, &exiling.zone)?;
    Ok(vec![Offer { id: OfferId(0), action: crate::game::wire::Action::Choose,
        choices: vec![host.zone_choice_slot(exiling.zone.choice())?] }])
}

pub fn respond_replacement(
    host: &dyn SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, mut window: Window, offer: &Offer, selection: &Selection,
    grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    let exiling = window.exiling.as_ref().ok_or_else(|| invalid_state("Library scan lost its replacement"))?;
    if !replacement_offers(host, state, catalog, &window, exiling, grant.actor())?.contains(offer)
        || !grant.matches_child_action(&offer.action)
    {
        return Err(invalid_state("Library exile replacement differs from the accepted choice"));
    }
    let bounds = bounds(host, state, catalog, window.parent, window.announcement)?;
    let parent = exact_parent(host, state, catalog, &window, bounds.actor)?.clone();
    let exiling = window.exiling.take().unwrap();
    let moves = exiling.zone.proposals().to_vec();
    let choice = entry::decode_zone_choice(exiling.zone.choice(), selection)?;
    let zone = host.resume_zone_change(state, catalog, exiling.zone, choice)?;
    settle(host, state, catalog, &parent, window, &bounds, exiling.owners, moves, zone)
}
