//! The opposing player's decision excludes one exiled spell from the shared cohort.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::{
    Action, Bounds, Catalog, ChoiceSlot, ChoiceValue, Error, EventId, EventKind, Exposure,
    NativeDecisionReceipt, ObjectRef, Offer, OfferId, SchedulerEvent, SeatId, Selection, State,
    Target, TopLibraryCast, Window, Work, events, exact_parent, invalid_state, issue_or_close, read_exposure,
};

const OPPONENT: &str = "top_library_choosing_opponent";
const EXCLUDE: &str = "top_library_excluded_card";

fn applies(plan: TopLibraryCast) -> bool {
    plan == TopLibraryCast::ExileEachUntilNonlandWithElection
}

fn opponents(state: &State, actor: SeatId) -> Vec<SeatId> {
    state.live_seats().filter(|&seat| seat != actor).collect()
}

#[derive(Default)]
struct Election {
    chosen: Option<(EventId, SeatId)>,
    excluded: Option<(EventId, ObjectRef)>,
}

fn recorded(state: &State, exposure: EventId, before: Option<EventId>) -> Result<Election, Error> {
    let bad = || invalid_state("Top-library election has a repeated or crossed decision");
    let mut record = Election::default();
    for row in events::events_after(state, exposure).iter()
        .take_while(|row| before.is_none_or(|end| row.id < end))
    {
        match &row.kind {
            EventKind::Scheduler(SchedulerEvent::TopLibraryOpponentChosen { seat })
                if row.cause == Some(exposure) =>
            {
                if record.chosen.replace((row.id, *seat)).is_some() { return Err(bad()); }
            }
            EventKind::Scheduler(SchedulerEvent::TopLibraryCardExcluded { seat, card })
                if row.cause == Some(exposure) =>
            {
                if !record.chosen.is_some_and(|(_, chosen)| chosen == *seat)
                    || record.excluded.replace((row.id, *card)).is_some()
                {
                    return Err(bad());
                }
            }
            _ => {}
        }
    }
    Ok(record)
}

pub fn auto_assign_opponent(
    host: &dyn crate::SchedulerFlowsHost,
    state: &mut State,
    exposure: EventId,
    bounds: &Bounds,
) -> Result<(), Error>
{
    if applies(bounds.plan) && let [seat] = opponents(state, bounds.actor).as_slice() {
        host.emit_caused_event(state, exposure, EventKind::Scheduler(
            SchedulerEvent::TopLibraryOpponentChosen { seat: *seat },
        ))?;
    }
    Ok(())
}

pub struct Ballot {
    pub actor: SeatId,
    slot: &'static str,
    options: Vec<ChoiceValue>,
}

pub fn ballot(
    host: &dyn crate::SchedulerFlowsHost,
    state: &State, catalog: &Catalog, window: &Window, exposure: EventId,
) -> Result<Option<Ballot>, Error>
{
    let opened = read_exposure(host, state, catalog, window.parent, window.announcement, exposure)?;
    if !applies(opened.bounds.plan) { return Ok(None); }
    let owner = opened.bounds.actor;
    exact_parent(host, state, catalog, window, owner)?;
    let record = recorded(state, exposure, None)?;
    Ok(match (record.chosen, record.excluded) {
        (None, None) => Some(Ballot { actor: owner, slot: OPPONENT, options:
            opponents(state, owner).into_iter().map(|seat| ChoiceValue::Target {
                target: Target::Player { seat },
            }).collect() }),
        (Some((_, actor)), None) if actor != owner && state.player(actor)?.in_game =>
            Some(Ballot { actor, slot: EXCLUDE, options: opened.domain.iter().map(|face| ChoiceValue::Target {
                target: Target::Object { object: face.object },
            }).collect() }),
        (Some(_), Some(_)) => None,
        _ => return Err(invalid_state("Top-library election lost its opposing decision owner")),
    })
}

pub fn offers(ballot: Ballot, actor: SeatId) -> Result<Vec<Offer>, Error> {
    if ballot.actor != actor || ballot.options.is_empty() {
        return Err(invalid_state("Top-library ballot is unavailable to this actor"));
    }
    Ok(vec![Offer { id: OfferId(0), action: Action::Choose, choices: vec![ChoiceSlot {
        id: ballot.slot.into(), min: 1, max: 1, options: ballot.options,
    }] }])
}

pub fn respond(
    host: &dyn crate::SchedulerFlowsHost,
    state: &mut State, catalog: &Catalog, window: Window, exposure: EventId, ballot: Ballot,
    offer: &Offer, selection: &Selection, grant: &NativeDecisionReceipt,
) -> Result<Work, Error> {
    let invalid = || invalid_state("Top-library ballot differs from the authenticated selection");
    let actor = ballot.actor;
    let slot = ballot.slot;
    if !offers(ballot, grant.actor())?.contains(offer) || !grant.matches_child_action(&offer.action) {
        return Err(invalid());
    }
    let [chosen] = selection.choices.as_slice() else { return Err(invalid()); };
    if chosen.slot != slot { return Err(invalid()); }
    let kind = match (slot, chosen.values.as_slice()) {
        (OPPONENT, [ChoiceValue::Target { target: Target::Player { seat } }]) =>
            SchedulerEvent::TopLibraryOpponentChosen { seat: *seat },
        (EXCLUDE, [ChoiceValue::Target { target: Target::Object { object } }]) =>
            SchedulerEvent::TopLibraryCardExcluded { seat: actor, card: *object },
        _ => return Err(invalid()),
    };
    if !offer.choices[0].options.contains(&chosen.values[0]) { return Err(invalid()); }
    let owner = read_exposure(host, state, catalog, window.parent, window.announcement, exposure)?.bounds.actor;
    let parent = exact_parent(host, state, catalog, &window, owner)?.clone();
    host.emit_caused_event(state, exposure, EventKind::Scheduler(kind))?;
    issue_or_close(host, state, catalog, &parent, window, owner)
}

pub fn cast_allowed(
    state: &State, exposure: EventId, opened: &Exposure<'_>, source: ObjectRef, before: Option<EventId>,
) -> bool {
    !applies(opened.bounds.plan) || recorded(state, exposure, before).is_ok_and(|record|
        record.excluded.is_some_and(|(_, card)| card != source))
}

pub fn historical_cast_allowed(state: &State, exposure: EventId, source: ObjectRef, at: EventId) -> bool {
    !events::event_at(state, exposure).is_some_and(|row| matches!(&row.kind,
        EventKind::Scheduler(SchedulerEvent::TopLibraryCastOpened { plan, .. }) if applies(*plan)))
        || recorded(state, exposure, Some(at)).is_ok_and(|record|
            record.excluded.is_some_and(|(_, card)| card != source))
}

pub fn validate_history(
    state: &State, exposure: EventId, opened: &Exposure<'_>, close: Option<EventId>,
) -> Result<(), Error> {
    let record = recorded(state, exposure, None)?;
    let invalid = || invalid_state("Saved top-library election differs from its opposing player or cohort");
    if !applies(opened.bounds.plan) {
        return if record.chosen.is_none() && record.excluded.is_none() { Ok(()) } else { Err(invalid()) };
    }
    if record.chosen.is_some_and(|(_, seat)| seat == opened.bounds.actor || state.player(seat).is_err())
        || record.excluded.is_some_and(|(_, card)| !opened.domain.iter().any(|face| face.object == card))
        || close.is_some_and(|close| record.excluded.is_none_or(|(when, _)| when >= close))
    {
        return Err(invalid());
    }
    Ok(())
}
