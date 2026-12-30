//! One actual draw attempt, routed through the ordinary zone replacement hold.

use super::{
    DepartureDemand, DepartureReceipt, DrawFacts, DrawMode, Event, EventError, EventId, EventKind,
    ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal, commit_zone_change_with_demands,
    prepare_zone_with_options, validate_zone_continuation,
};
use crate::game::artifacts::{CardId, Catalog};
use crate::game::scheduler::{SchedulerEvent, Step, turn};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::Viewer;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawProgress {
    Empty,
    Zone(ZoneProgress),
}

/// Trusted result held by the resolution owner. The public draw occurrence
/// never contains an exact hidden predecessor or newly drawn hand object.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawResult {
    Empty,
    Drawn {
        card: ObjectRef,
        event: EventId,
        arrival: ZoneArrival,
    },
    Replaced {
        arrival: ZoneArrival,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OpeningDrawReason {
    OpeningHand,
    Mulligan,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawReason {
    Opening(OpeningDrawReason),
    Occurrence(Option<EventId>),
}

fn requested_draw(state: &State, seat: SeatId) -> Result<Option<ZoneProposal>, EventError> {
    if !state.player(seat)?.in_game {
        return Err(EventError::Invalid("draw recipient is not live"));
    }
    let Some(top) = state.top_of_library(seat) else {
        return Ok(None);
    };
    let proposal = ZoneProposal::for_object(state, top, Zone::Hand, None)?;
    if proposal.origin != Zone::Library || proposal.owner != seat {
        return Err(EventError::Invalid(
            "draw needs its actual owned library top",
        ));
    }
    Ok(Some(proposal))
}

pub fn prepare_draw_one(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<DrawProgress, EventError> {
    let Some(proposal) = requested_draw(state, seat)? else {
        return Ok(DrawProgress::Empty);
    };
    Ok(DrawProgress::Zone(prepare_zone_with_options(
        state,
        catalog,
        vec![proposal],
        ZoneOptions {
            cause,
            ..ZoneOptions::default()
        },
    )?))
}

pub fn validate_draw_continuation(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
    saved: &ZoneContinuation,
) -> Result<(), EventError> {
    let Some(proposal) = requested_draw(state, seat)? else {
        return Err(EventError::Invalid("held draw has no actual library top"));
    };
    if saved.proposals() != [proposal]
        || saved.options()
            != &(ZoneOptions {
                cause,
                ..ZoneOptions::default()
            })
    {
        return Err(EventError::Invalid(
            "held draw differs from its exact proposal",
        ));
    }
    validate_zone_continuation(state, catalog, saved)
}

/// Opening hands and mulligan redraws use the same exact hidden movement as an
/// in-play draw. They retain their setup reason without an in-play ordinal.
pub fn commit_opening_draw(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    reason: OpeningDrawReason,
) -> Result<DrawResult, EventError> {
    if !super::has_event_time(state) || turn(state).step != Step::Opening || state.turn_sequence() != 0 {
        return Err(EventError::Invalid("opening draws require actual V6 setup"));
    }
    let cause = match reason {
        OpeningDrawReason::OpeningHand if state.revision() == 0 => None,
        OpeningDrawReason::OpeningHand => return Err(EventError::Invalid("opening hands have already been dealt")),
        OpeningDrawReason::Mulligan => Some(super::journal(state).iter().rev()
            .find(|row| matches!(row.kind, EventKind::Scheduler(
                SchedulerEvent::MulliganDeclared { seat: owner, .. }
                | SchedulerEvent::MulliganRedrawn { seat: owner, .. }
            ) if owner == seat))
            .filter(|row| matches!(row.kind, EventKind::Scheduler(SchedulerEvent::MulliganDeclared { .. })))
            .map(|row| row.id)
            .ok_or(EventError::Invalid("mulligan draw lacks its actual declaration"))?),
    };
    let draft = match prepare_draw_one(state, catalog, seat, cause)? {
        DrawProgress::Empty => None,
        DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
        DrawProgress::Zone(ZoneProgress::Awaiting(_)) => return Err(EventError::Unsupported("opening draw requires an unrepresented replacement choice")),
    };
    commit_draw_one(state, catalog, seat, DrawMode::Opening, draft)
}

pub fn commit_draw_one(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: DrawMode,
    draft: Option<ZoneDraft>,
) -> Result<DrawResult, EventError> {
    let current = requested_draw(state, seat)?;
    let Some(draft) = draft else {
        if current.is_some() {
            return Err(EventError::Invalid(
                "empty draw still has a live library top",
            ));
        }
        state.mark_empty_draw_attempt(seat)?;
        return Ok(DrawResult::Empty);
    };
    let proposal = current.ok_or(EventError::Invalid("prepared draw lost its library top"))?;
    if draft.proposals() != [proposal] || !draft.options().enters_tapped.is_empty() {
        return Err(EventError::Invalid(
            "prepared draw was bound to another move",
        ));
    }
    let mut moved = commit_zone_change_with_demands(
        state,
        catalog,
        draft,
        BTreeMap::from([(proposal.object, DepartureDemand::default())]),
    )?;
    let arrival = moved
        .pop()
        .ok_or(EventError::Invalid("draw movement has no actual arrival"))?;
    if arrival.destination != Zone::Hand {
        return Ok(DrawResult::Replaced { arrival });
    }
    let event = super::occurrences::publish_committed_draw_with_cause(
        state,
        catalog,
        seat,
        mode,
        Some(arrival.event),
    )?;
    Ok(DrawResult::Drawn {
        card: arrival.object,
        event,
        arrival,
    })
}

/// Identity and provenance read from the same actual private movement
/// that supplied the independent public draw count.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PrivateDrawOccurrence {
    pub event: EventId,
    pub object: ObjectRef,
    pub definition: CardId,
    pub facts: Option<DrawFacts>,
    pub reason: DrawReason,
}

pub fn owner_draw_occurrence(
    state: &State,
    viewer: &Viewer,
    event: EventId,
) -> Option<PrivateDrawOccurrence> {
    let Viewer::Seat(owner) = *viewer else { return None };
    let row = super::event_at(state, event)?;
    let EventKind::CardDrawn { seat, facts } = row.kind else { return None };
    if owner != seat || !state.player(owner).is_ok_and(|player| player.in_game) {
        return None;
    }
    let movement = super::event_at(state, row.cause?)?;
    let draw = draw_departure(state, owner, movement.id)?;
    Some(PrivateDrawOccurrence {
        event,
        object: draw.arrival,
        definition: draw.before.definition.clone(),
        facts,
        reason: occurrence_reason(state, owner, facts, movement)?,
    })
}

fn occurrence_reason(state: &State, owner: SeatId, facts: Option<DrawFacts>, movement: &Event) -> Option<DrawReason> {
    if facts.is_some() {
        return Some(DrawReason::Occurrence(movement.cause));
    }
    let reason = match movement.cause {
        None if super::event_time(state, movement.id)?.revision == 0 => OpeningDrawReason::OpeningHand,
        Some(cause) if matches!(super::event_at(state, cause)?.kind, EventKind::Scheduler(
            SchedulerEvent::MulliganDeclared { seat, .. }) if seat == owner) => OpeningDrawReason::Mulligan,
        _ => return None,
    };
    Some(DrawReason::Opening(reason))
}

fn draw_departure(state: &State, owner: SeatId, movement: EventId) -> Option<&DepartureReceipt> {
    let previous = state.events.private_zone_links.get(&movement)?.owned_draw_predecessor(owner)?;
    super::departure(state, previous).filter(|draw| {
        draw.event == movement && draw.before.owner == owner && draw.before.origin == Zone::Library
            && draw.destination == Zone::Hand && state.recognized_incarnation(draw.arrival)
    })
}

pub(super) fn validate_draw_arrival(
    state: &State,
    owner: SeatId,
    movement: Option<EventId>,
) -> Result<(), EventError> {
    let movement = movement.ok_or(EventError::Invalid("draw lacks its actual card movement"))?;
    let draw = draw_departure(state, owner, movement).ok_or(
        EventError::Invalid("draw lacks its owner's exact hidden card movement"),
    )?;
    if !state.object(draw.arrival).is_ok_and(|card| card.zone == Zone::Hand)
        || super::events_after(state, movement).iter().any(|row| {
            row.cause == Some(movement) && matches!(row.kind, EventKind::CardDrawn { .. })
        })
    {
        return Err(EventError::Invalid("draw card movement is stale or already consumed"));
    }
    Ok(())
}

pub(super) fn validate_draw_history(state: &State) -> Result<(), EventError> {
    let mut actual = super::subscriptions::DrawHistory::default();
    let mut consumed = BTreeSet::new();
    for Event { id, cause, kind } in super::journal(state) {
        let EventKind::CardDrawn { seat, facts } = kind else { continue };
        let time = super::event_time(state, *id)
            .ok_or(EventError::Invalid("draw history lacks its actual time"))?;
        if state.player(*seat).is_err() || !cause.is_some_and(|movement| {
            consumed.insert(movement) && draw_departure(state, *seat, movement).is_some()
                && super::event_time(state, movement) == Some(time)
                && super::event_at(state, movement)
                    .and_then(|row| occurrence_reason(state, *seat, *facts, row)).is_some()
        }) {
            return Err(EventError::Invalid("draw history differs from its actual ordered arrivals"));
        }
        let Some(facts) = facts else {
            if time.step != Step::Opening || time.turn_sequence != 0 {
                return Err(EventError::Invalid("in-game draw has no ordinal"));
            }
            continue;
        };
        let own_step = time.step == Step::Draw && time.active_player == Some(*seat);
        let expected = actual.advance(*seat, time.turn_sequence, own_step)?;
        if *facts != expected || time.turn_sequence == 0 {
            return Err(EventError::Invalid("draw history differs from its actual ordered arrivals"));
        }
    }
    if actual != state.events.draws {
        return Err(EventError::Invalid("saved draw counts do not match the committed history"));
    }
    Ok(())
}

/// Validate one exact current hand occurrence against a committed public draw.
/// The caller must supply an already authorized owner's hand reference.
pub(crate) fn drawn_card_matches(
    state: &State,
    owner: SeatId,
    card: ObjectRef,
    event: EventId,
) -> bool {
    let Some(predecessor) = card
        .incarnation
        .checked_sub(1)
        .map(|incarnation| ObjectRef {
            incarnation,
            ..card
        })
    else {
        return false;
    };
    let Some(draw) = super::event_at(state, event) else {
        return false;
    };
    matches!(&draw.kind, super::EventKind::CardDrawn { seat, .. } if *seat == owner)
        && super::departure(state, predecessor).is_some_and(|departure| {
            draw.cause == Some(departure.event)
                && departure.arrival == card
                && departure.before.owner == owner
                && departure.before.origin == Zone::Library
                && departure.destination == Zone::Hand
        })
        && state
            .object(card)
            .is_ok_and(|current| current.owner == owner && current.zone == Zone::Hand)
}
