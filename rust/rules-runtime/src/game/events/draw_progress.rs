//! One actual draw attempt, routed through the ordinary zone replacement hold.

use super::{
    DepartureDemand, DrawMode, EventError, EventId, ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal, commit_zone_change_with_demands,
    prepare_zone_with_options, validate_zone_continuation,
};
use crate::game::artifacts::Catalog;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use std::collections::BTreeMap;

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
