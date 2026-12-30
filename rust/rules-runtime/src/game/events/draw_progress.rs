//! One actual draw attempt, routed through the ordinary zone replacement hold.

use super::library_disclosure::require_live_seat;
use super::replacement_order::{apnap_ranks, require_nonzero_event};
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
use serde::{Deserialize, Serialize};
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

fn is_owner_draw_departure(draw: &DepartureReceipt, owner: SeatId, movement: EventId) -> bool {
    draw.event == movement
        && draw.before.owner == owner
        && draw.before.origin == Zone::Library
        && draw.destination == Zone::Hand
}

fn requested_draw(state: &State, seat: SeatId) -> Result<Option<ZoneProposal>, EventError> {
    require_live_seat(state, seat, "draw recipient is not live")?;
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
    if draft.proposals() != [proposal]
        || !draft.options().enters_tapped.is_empty()
        || !draft.options().entry_counters.is_empty()
    {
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
    super::departure(state, previous)
        .filter(|draw| is_owner_draw_departure(draw, owner, movement) && state.recognized_incarnation(draw.arrival))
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
        && draw.cause.is_some_and(|movement| {
            super::departure(state, predecessor)
                .is_some_and(|departure| is_owner_draw_departure(departure, owner, movement) && departure.arrival == card)
        })
        && state
            .object(card)
            .is_ok_and(|current| current.owner == owner && current.zone == Zone::Hand)
}

/// Typed classification for draw-replacement and draw-reveal continuations.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DrawReplacementKind {
    Discard,
    Mill,
    DredgeMill,
    LibraryBottom,
    LibraryKind,
    MiracleReveal,
    Reveal,
}

impl DrawReplacementKind {
    /// Whether this kind replaces the draw move itself rather than offering a
    /// reveal alongside or immediately after the draw.
    pub fn replaces_draw(self) -> bool {
        matches!(
            self,
            Self::Discard | Self::Mill | Self::DredgeMill | Self::LibraryBottom | Self::LibraryKind
        )
    }

    pub fn requires_private_disclosure(self) -> bool {
        matches!(self, Self::LibraryKind | Self::MiracleReveal | Self::Reveal)
    }

    pub fn decision_family(self) -> &'static str {
        match self {
            Self::Discard => "draw.discard",
            Self::Mill | Self::DredgeMill => "draw.replacement",
            Self::LibraryBottom => "draw.library_bottom",
            Self::LibraryKind => "draw.library_kind",
            Self::MiracleReveal => "draw.miracle_reveal",
            Self::Reveal => "draw.reveal",
        }
    }

    pub fn replacement_resume_kind(self) -> Option<super::replacement_order::ReplacementResumeKind> {
        use super::replacement_order::ReplacementResumeKind as R;
        match self {
            Self::Discard | Self::Mill => Some(R::DrawDiscardOrMill),
            Self::DredgeMill => Some(R::DrawDredgeMill),
            Self::LibraryBottom | Self::LibraryKind => Some(R::DrawLibraryChoiceMove),
            Self::MiracleReveal | Self::Reveal => None,
        }
    }

    pub fn replacement_resume_tag(self) -> Option<&'static str> {
        self.replacement_resume_kind().map(|kind| kind.tag())
    }
}

/// Tracks one active draw-replacement continuation across suspension and resume.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DrawReplacementProgress {
    pub seat: SeatId,
    pub kind: DrawReplacementKind,
    pub remaining_draws: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cause: Option<EventId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub chosen_objects: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub choice_key: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub applied_event: Option<EventId>,
}

impl DrawReplacementProgress {
    pub fn new(
        seat: SeatId,
        kind: DrawReplacementKind,
        remaining_draws: u32,
        cause: Option<EventId>,
    ) -> Result<Self, EventError> {
        if remaining_draws == 0 {
            return Err(EventError::Invalid(
                "draw replacement progress requires at least one pending draw",
            ));
        }
        if let Some(event) = cause {
            require_nonzero_event(
                event,
                "draw replacement progress has an invalid cause event",
            )?;
        }
        Ok(Self {
            seat,
            kind,
            remaining_draws,
            cause,
            chosen_objects: Vec::new(),
            choice_key: None,
            applied_event: None,
        })
    }

    pub fn validate(&self, state: &State) -> Result<(), EventError> {
        require_live_seat(
            state,
            self.seat,
            "draw replacement recipient is not live",
        )?;
        if self.remaining_draws == 0 {
            return Err(EventError::Invalid(
                "draw replacement progress has no remaining draws",
            ));
        }
        if self
            .cause
            .is_some_and(|event| super::event_at(state, event).is_none())
        {
            return Err(EventError::Invalid(
                "draw replacement progress lacks its committed cause",
            ));
        }
        if self
            .applied_event
            .is_some_and(|event| super::event_at(state, event).is_none())
        {
            return Err(EventError::Invalid(
                "draw replacement progress lacks its applied event",
            ));
        }
        validate_chosen_objects(state, self.seat, &self.chosen_objects)
    }

    pub fn record_choice(
        &mut self,
        state: &State,
        objects: Vec<ObjectRef>,
        choice_key: Option<String>,
    ) -> Result<(), EventError> {
        if self.remaining_draws == 0 {
            return Err(EventError::Invalid(
                "draw replacement progress has no remaining draws",
            ));
        }
        if self.applied_event.is_some() {
            return Err(EventError::Invalid(
                "draw replacement choice was already applied",
            ));
        }
        if choice_key.as_deref() == Some("") {
            return Err(EventError::Invalid(
                "draw replacement choice key cannot be empty",
            ));
        }
        validate_chosen_objects(state, self.seat, &objects)?;
        self.chosen_objects = objects;
        self.choice_key = choice_key;
        Ok(())
    }

    /// Records the committed replacement event and decrements the pending draw
    /// count. Returns `true` when all draws in this progress batch are settled.
    pub fn advance_after_commit(&mut self, event: EventId) -> Result<bool, EventError> {
        require_nonzero_event(
            event,
            "draw replacement commit requires a real event ID",
        )?;
        if self.applied_event == Some(event) {
            return Err(EventError::Invalid(
                "draw replacement event was already applied",
            ));
        }
        self.remaining_draws = self
            .remaining_draws
            .checked_sub(1)
            .ok_or(EventError::Invalid(
                "draw replacement progress already completed",
            ))?;
        self.applied_event = Some(event);
        Ok(self.remaining_draws == 0)
    }
}

fn validate_chosen_objects(
    state: &State,
    seat: SeatId,
    objects: &[ObjectRef],
) -> Result<(), EventError> {
    let mut seen = BTreeSet::new();
    for &reference in objects {
        if !seen.insert(reference)
            || !state
                .object(reference)
                .is_ok_and(|card| card.owner == seat)
        {
            return Err(EventError::Invalid(
                "draw replacement objects must be distinct and owned by the drawing seat",
            ));
        }
    }
    Ok(())
}

/// Ordered team/shared draw sequence with per-seat remaining draw counts.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TeamDrawOrder {
    pub team_seats: Vec<SeatId>,
    pub cursor: usize,
    pub draws_per_seat: BTreeMap<SeatId, u32>,
}

impl TeamDrawOrder {
    pub fn next_seat(&self) -> Option<SeatId> {
        self.team_seats
            .get(self.cursor..)
            .and_then(|slice| slice.iter().copied().find(|&seat| self.remaining_for(seat) > 0))
    }

    pub fn remaining_for(&self, seat: SeatId) -> u32 {
        self.draws_per_seat.get(&seat).copied().unwrap_or(0)
    }

    pub fn is_complete(&self) -> bool {
        self.next_seat().is_none()
    }

    /// Consumes one draw for the next ordered seat and advances the cursor
    /// when that seat's remaining draw count reaches zero.
    pub fn advance_one(&mut self) -> Result<Option<SeatId>, EventError> {
        while let Some(&seat) = self.team_seats.get(self.cursor) {
            let remaining = self.draws_per_seat.get_mut(&seat).ok_or(EventError::Invalid(
                "team draw order references a seat with no draw entry",
            ))?;
            if *remaining == 0 {
                self.cursor += 1;
                continue;
            }
            *remaining -= 1;
            if *remaining == 0 {
                self.cursor += 1;
            }
            return Ok(Some(seat));
        }
        Ok(None)
    }
}

/// Build a validated draw order for simultaneous/team draws. If
/// `preferred_order` is supplied it must be an exact permutation of the live
/// seats with positive draws; otherwise APNAP order is used.
pub fn order_team_draws(
    state: &State,
    draws: &[(SeatId, u32)],
    apnap: &[SeatId],
    preferred_order: Option<&[SeatId]>,
) -> Result<TeamDrawOrder, EventError> {
    let ranks = apnap_ranks(apnap, "team draw APNAP order repeats a seat")?;

    let mut draws_per_seat = BTreeMap::<SeatId, u32>::new();
    for &(seat, count) in draws {
        require_live_seat(state, seat, "team draw recipient is not live")?;
        if count == 0 {
            continue;
        }
        if !ranks.contains_key(&seat) {
            return Err(EventError::Invalid(
                "team draw recipient is absent from APNAP order",
            ));
        }
        let total = draws_per_seat.entry(seat).or_default();
        *total = total
            .checked_add(count)
            .ok_or(EventError::Invalid("team draw count overflow"))?;
    }

    let team_seats = if let Some(preferred) = preferred_order {
        let mut seen = BTreeSet::new();
        for &seat in preferred {
            if !seen.insert(seat) || !draws_per_seat.contains_key(&seat) {
                return Err(EventError::Invalid(
                    "team draw preferred order does not match active drawing seats",
                ));
            }
        }
        if seen.len() != draws_per_seat.len() {
            return Err(EventError::Invalid(
                "team draw preferred order omits a drawing seat",
            ));
        }
        preferred.to_vec()
    } else {
        let mut ordered: Vec<_> = draws_per_seat.keys().copied().collect();
        ordered.sort_by_key(|seat| ranks[seat]);
        ordered
    };

    Ok(TeamDrawOrder {
        team_seats,
        cursor: 0,
        draws_per_seat,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn draw_replacement_kind_metadata_matches_resume_tags() {
        assert!(DrawReplacementKind::Discard.replaces_draw());
        assert!(DrawReplacementKind::Mill.replaces_draw());
        assert!(DrawReplacementKind::DredgeMill.replaces_draw());
        assert!(DrawReplacementKind::LibraryBottom.replaces_draw());
        assert!(DrawReplacementKind::LibraryKind.replaces_draw());
        assert!(!DrawReplacementKind::MiracleReveal.replaces_draw());
        assert!(!DrawReplacementKind::Reveal.replaces_draw());

        assert_eq!(
            DrawReplacementKind::Discard.replacement_resume_tag(),
            Some("draw_discard_or_mill")
        );
        assert_eq!(
            DrawReplacementKind::Mill.replacement_resume_tag(),
            Some("draw_discard_or_mill")
        );
        assert_eq!(
            DrawReplacementKind::DredgeMill.replacement_resume_tag(),
            Some("draw_dredge_mill")
        );
        assert_eq!(
            DrawReplacementKind::LibraryBottom.replacement_resume_tag(),
            Some("draw_library_choice_move")
        );
        assert_eq!(
            DrawReplacementKind::LibraryKind.replacement_resume_tag(),
            Some("draw_library_choice_move")
        );
        assert_eq!(DrawReplacementKind::MiracleReveal.replacement_resume_tag(), None);
        assert_eq!(DrawReplacementKind::Reveal.replacement_resume_tag(), None);
        assert!(DrawReplacementKind::MiracleReveal.requires_private_disclosure());
        assert!(DrawReplacementKind::LibraryKind.requires_private_disclosure());
        assert!(!DrawReplacementKind::Discard.requires_private_disclosure());
    }

    #[test]
    fn draw_replacement_progress_advances_to_completion() {
        let mut progress =
            DrawReplacementProgress::new(SeatId(0), DrawReplacementKind::DredgeMill, 2, None)
                .unwrap();
        assert!(!progress.advance_after_commit(EventId(10)).unwrap());
        assert_eq!(progress.remaining_draws, 1);
        assert_eq!(progress.applied_event, Some(EventId(10)));
        assert!(progress.advance_after_commit(EventId(10)).is_err());
        assert!(progress.advance_after_commit(EventId(11)).unwrap());
        assert_eq!(progress.remaining_draws, 0);
        assert!(progress.advance_after_commit(EventId(12)).is_err());
        assert!(
            DrawReplacementProgress::new(SeatId(0), DrawReplacementKind::Discard, 0, None).is_err()
        );
    }

    #[test]
    fn team_draw_order_advances_seat_by_seat() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let mut order = TeamDrawOrder {
            team_seats: vec![b, a],
            cursor: 0,
            draws_per_seat: BTreeMap::from([(a, 1), (b, 2)]),
        };
        assert_eq!(order.next_seat(), Some(b));
        assert_eq!(order.advance_one().unwrap(), Some(b));
        assert_eq!(order.advance_one().unwrap(), Some(b));
        assert_eq!(order.advance_one().unwrap(), Some(a));
        assert_eq!(order.advance_one().unwrap(), None);
        assert!(order.is_complete());
    }
}
