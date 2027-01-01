//! One actual draw attempt, routed through the ordinary zone replacement hold.

use super::library_disclosure::require_live_seat;
use super::replacement_order::{apnap_ranks, require_nonzero_event};
use super::{
    DepartureDemand, DepartureReceipt, DrawFacts, DrawMode, Event, EventError, EventId, EventKind,
    ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal, commit_zone_change_with_demands,
    prepare_zone_with_options, validate_zone_continuation,
};
use crate::game::artifacts::{CardId, Catalog, DrawReplacementRule, EntryRule};
use crate::game::scheduler::{SchedulerEvent, Step, turn};
use crate::game::state::{GameResult, ObjectRef, SeatId, State, Zone};
use crate::game::wire::Viewer;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawProgress {
    Prohibited,
    Empty,
    Zone(ZoneProgress),
}

/// Trusted result held by the resolution owner. The public draw occurrence
/// never contains an exact hidden predecessor or newly drawn hand object.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawResult {
    /// A live restriction prevented the draw without an empty-library attempt.
    Prohibited,
    /// One attempt consumed without a draw, even when no cards remained.
    ExiledForTurn,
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
    HandExileRedraw(EventId),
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

/// A mandatory draw replacement is checked before preparing any hand move.
/// An unresolved competing replacement requires affected-player ordering.
fn exile_turn_draw(
    state: &State, catalog: &Catalog, seat: SeatId,
) -> Result<bool, EventError> {
    if catalog.schema_version() < 6 || state.turn_sequence() == 0 {
        return Ok(false);
    }
    if !active_battlefield_draw_rules(state, catalog, seat)?
        .contains(&DrawReplacementRule::ExileTopTwoForTurnPlay)
    {
        return Ok(false);
    }
    if !super::has_event_time(state) {
        return Err(EventError::Invalid("draw exile needs event time"));
    }
    if !available_dredge_options(state, catalog, seat).is_empty()
        || !checked_draw_multipliers(state, catalog, seat)?.is_empty()
        || (state.top_of_library(seat).is_none() && checked_win_empty_library(state, catalog, seat)?)
    {
        return Err(EventError::Unsupported("competing draw replacements need a live ordering choice"));
    }
    Ok(true)
}

fn draw_exile_proposals(state: &State, seat: SeatId) -> Result<Vec<ZoneProposal>, EventError> {
    state.scry_candidates(seat, 2)?.into_iter()
        .map(|card| ZoneProposal::for_object(state, card, Zone::Exile, None))
        .collect()
}

fn commit_turn_exile(
    state: &mut State, catalog: &Catalog, seat: SeatId, draft: Option<ZoneDraft>,
) -> Result<DrawResult, EventError> {
    use crate::game::state::{PermittedPlayPrice, PlayPermissionDuration};
    let proposals = draw_exile_proposals(state, seat)?;
    let Some(draft) = draft else {
        return if proposals.is_empty() {
            Ok(DrawResult::ExiledForTurn)
        } else {
            Err(EventError::Invalid("draw exile lost its prepared library cards"))
        };
    };
    let cause = draft.options().cause;
    if proposals.is_empty() || draft.proposals() != proposals.as_slice()
        || draft.options() != &(ZoneOptions { cause, ..Default::default() })
    {
        return Err(EventError::Invalid("draw exile needs the exact current library prefix"));
    }
    let demands = proposals.iter()
        .map(|proposal| (proposal.object, DepartureDemand::default())).collect();
    let arrivals = commit_zone_change_with_demands(state, catalog, draft, demands)?;
    let proof = super::publish_face_up_exile_with_duration(
        state, seat, &arrivals, cause, PermittedPlayPrice::Printed, PlayPermissionDuration::ThisTurn,
    )?;
    if !proof.arrivals().is_empty() {
        state.bank_play_permissions(&proof)?;
    }
    Ok(DrawResult::ExiledForTurn)
}

fn draw_is_limited(state: &State, catalog: &Catalog, seat: SeatId) -> Result<bool, EventError> {
    if catalog.schema_version() < 6 || turn(state).number == 0 {
        return Ok(false);
    }
    let turn_number = state.turn_sequence();
    if !super::journal(state).iter().rev().any(|row| matches!(row.kind,
        EventKind::CardDrawn { seat: drawer, facts: Some(facts) }
            if drawer == seat && facts.turn == turn_number
    )) {
        return Ok(false);
    }
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    for card in state.battlefield().filter(|card| !card.phased_out && !card.face_down) {
        let Some(active) = crate::game::layers::active_source_abilities(&read, card.reference())
            .map_err(EventError::Dependency)? else { continue };
        if active.programs.iter().any(|ability| matches!(
            ability.kind,
            crate::game::artifacts::AbilityKind::Entry { rule: EntryRule::DrawLimit { opponents_only } }
                if !opponents_only || card.controller != seat
        )) {
            return Ok(true);
        }
    }
    Ok(false)
}

pub fn prepare_draw_one(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<DrawProgress, EventError> {
    if draw_is_limited(state, catalog, seat)? {
        return Ok(DrawProgress::Prohibited);
    }
    if exile_turn_draw(state, catalog, seat)? {
        let proposals = draw_exile_proposals(state, seat)?;
        if proposals.is_empty() {
            return Ok(DrawProgress::Empty);
        }
        let progress = prepare_zone_with_options(state, catalog, proposals, ZoneOptions {
            cause, ..Default::default()
        })?;
        if matches!(progress, ZoneProgress::Awaiting(_)) {
            return Err(EventError::Unsupported("draw exile needs a multi-card move choice"));
        }
        return Ok(DrawProgress::Zone(progress));
    }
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
    if draw_is_limited(state, catalog, seat)? {
        return Err(EventError::Invalid("ordinary held draw is now prohibited"));
    }
    if exile_turn_draw(state, catalog, seat)? {
        return Err(EventError::Invalid("ordinary held draw now requires exile"));
    }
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
        OpeningDrawReason::HandExileRedraw(action) => {
            let valid = super::event_at(state, action)
                .filter(|row| super::event_time(state, row.id).is_some_and(|stamp|
                    stamp.revision == state.revision()))
                .is_some_and(|row| matches!(row.kind, EventKind::Scheduler(
                    SchedulerEvent::OpeningHandExileRedraw { seat: owner, draw_count, .. })
                    if owner == seat && super::events_after(state, action).iter().filter(|event|
                        event.cause == Some(action) && matches!(event.kind, EventKind::ZoneChanged {
                            origin: Zone::Library, destination: Zone::Hand, ..
                        })).count() < draw_count));
            if !valid { return Err(EventError::Invalid("opening redraw lacks its actual exile payment")); }
            Some(action)
        }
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
        DrawProgress::Prohibited => return Err(EventError::Invalid("opening draw cannot be limited")),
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
    commit_draw_one_window(state, catalog, seat, mode, draft, false)
}

fn commit_draw_one_window(
    state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode,
    draft: Option<ZoneDraft>, miracle_window: bool,
) -> Result<DrawResult, EventError> {
    if mode == DrawMode::DuringPlay && draw_is_limited(state, catalog, seat)? {
        return Ok(DrawResult::Prohibited);
    }
    if mode == DrawMode::DuringPlay && exile_turn_draw(state, catalog, seat)? {
        return commit_turn_exile(state, catalog, seat, draft);
    }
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
    if mode == DrawMode::DuringPlay && !miracle_window
        && draft.is_single_hand_arrival(proposal.object)
        && state.object(proposal.object).is_ok_and(|card|
            crate::game::scheduler::miracle::permission(catalog, &card.definition).is_some())
        && !super::journal(state).iter().rev().any(|row| matches!(row.kind,
            EventKind::CardDrawn { seat: actual, facts: Some(facts) }
                if actual == seat && facts.turn == turn(state).number))
    {
        return Err(EventError::Unsupported("this draw owner needs an as-drawn Miracle continuation"));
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
    if mode == DrawMode::DuringPlay {
        super::first_draw_reveal::publish(state, catalog, seat, arrival.object, event)?;
    }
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
        Some(cause) if matches!(super::event_at(state, cause)?.kind, EventKind::Scheduler(
            SchedulerEvent::OpeningHandExileRedraw { seat, .. }) if seat == owner) =>
                OpeningDrawReason::HandExileRedraw(cause),
        _ => return None,
    };
    Some(DrawReason::Opening(reason))
}

fn draw_departure(state: &State, owner: SeatId, movement: EventId) -> Option<&DepartureReceipt> {
    let previous = state.events.private_zone_links.get(&movement)?.owned_draw_predecessor(owner)?;
    super::departure(state, previous)
        .filter(|draw| is_owner_draw_departure(draw, owner, movement) && state.recognized_incarnation(draw.arrival))
}

/// Witness for Miracle history after the drawn incarnation has left hand.
pub(crate) fn historical_first_draw(
    state: &State, seat: SeatId, source: ObjectRef, definition: &str, draw: EventId,
) -> bool {
    let Some(row) = super::event_at(state, draw) else { return false };
    matches!(row.kind, EventKind::CardDrawn { seat: actor, facts: Some(facts) }
        if actor == seat && facts.ordinal == 1)
        && row.cause.and_then(|movement| draw_departure(state, seat, movement))
            .is_some_and(|departure| departure.arrival == source && departure.before.definition == definition)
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

/// Typed specification for dredge, draw-multiplication, and empty-library win
/// draw replacements (`W6M4B-Spec-DredgeDraw`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum DrawReplacementSpec {
    /// CR 702.52a: Instead of drawing a card, mill `mill_count` cards and
    /// return the dredge source card from graveyard to hand.
    Dredge { mill_count: u32 },
    /// CR 614.6: Multiply each affected draw by `factor`. When
    /// `after_first_in_own_draw_step` is true (e.g. Teferi's Ageless Insight),
    /// the player's first draw in each of their own draw steps is not replaced.
    MultiplyDraws {
        factor: u32,
        #[serde(default)]
        after_first_in_own_draw_step: bool,
    },
    /// Instead of drawing from an empty library, the drawing player wins the
    /// game (e.g. Laboratory Maniac / Jace, Wielder of Mysteries).
    WinEmptyLibrary,
    ExileTopTwoForTurnPlay,
}

impl DrawReplacementSpec {
    pub fn validate(self) -> Result<(), EventError> {
        match self {
            Self::Dredge { mill_count } => {
                if mill_count == 0 {
                    return Err(EventError::Invalid("dredge mill count must be positive"));
                }
                Ok(())
            }
            Self::MultiplyDraws { factor, .. } => {
                if factor == 0 {
                    return Err(EventError::Invalid("draw multiplier factor must be positive"));
                }
                Ok(())
            }
            Self::WinEmptyLibrary | Self::ExileTopTwoForTurnPlay => Ok(()),
        }
    }

    /// True when this spec replaces a draw attempt with a non-draw event
    /// (suppressing `EventKind::CardDrawn`).
    pub fn replaces_draw(self) -> bool {
        matches!(self, Self::Dredge { .. } | Self::WinEmptyLibrary | Self::ExileTopTwoForTurnPlay)
    }

    pub fn replacement_kind(self) -> Option<DrawReplacementKind> {
        match self {
            Self::Dredge { .. } => Some(DrawReplacementKind::DredgeMill),
            Self::MultiplyDraws { .. } | Self::WinEmptyLibrary | Self::ExileTopTwoForTurnPlay => None,
        }
    }
}

/// Trusted outcome produced when a `DrawReplacementSpec` replaces one draw.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DrawReplacementOutcome {
    /// Dredge replaced the draw without emitting `EventKind::CardDrawn`.
    Dredged {
        milled: Vec<ZoneArrival>,
        returned: ZoneArrival,
    },
    /// Empty-library win replaced the draw without emitting `CardDrawn` or
    /// setting `attempted_empty_draw`.
    WonEmptyLibrary { winner: SeatId, event: EventId },
    /// The draw was replaced, but a static rule prohibited the win.
    WinProhibited,
}

/// Trusted result of committing one draw attempt with live
/// battlefield/graveyard `EntryRule::DrawReplacement` hooks consulted.
#[derive(Clone, Debug, Eq, PartialEq)]
#[allow(dead_code)]
pub enum DrawWithReplacementResult {
    Draw(DrawResult),
    Replaced(DrawReplacementOutcome),
}

fn active_battlefield_draw_rules(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<Vec<DrawReplacementRule>, EventError> {
    if !state.player(seat)?.in_game {
        return Ok(Vec::new());
    }
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut rules = Vec::new();
    for card in state.battlefield().filter(|card| {
        !card.phased_out && !card.face_down && card.controller == seat
    }) {
        let source_definition_id = state
            .copied_token_form(card.reference())
            .map_or(&card.definition, |form| &form.definition);
        let Some(definition) = catalog.card(source_definition_id) else { continue; };
        for ability in &definition.abilities {
            if let crate::game::artifacts::AbilityKind::Entry {
                rule: EntryRule::DrawReplacement { rule },
            } = &ability.kind
                && (catalog.schema_version() < 6
                    || read.ability_available(card.reference(), &ability.id).map_err(EventError::Dependency)?)
            {
                rules.push(*rule);
            }
        }
    }
    Ok(rules)
}

/// Collects active `DrawReplacementSpec::MultiplyDraws` rules from live,
/// face-up, phased-in battlefield permanents controlled by `seat`.
#[allow(dead_code)]
pub fn active_draw_multipliers(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Vec<DrawReplacementSpec> {
    checked_draw_multipliers(state, catalog, seat).unwrap_or_default()
}

fn checked_draw_multipliers(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Result<Vec<DrawReplacementSpec>, EventError> {
    Ok(active_battlefield_draw_rules(state, catalog, seat)?
        .into_iter()
        .filter(|rule| matches!(rule, DrawReplacementRule::MultiplyDraws { .. }))
        .map(DrawReplacementRule::to_spec)
        .collect())
}

/// True when `seat` controls a live, face-up, phased-in battlefield permanent
/// with `EntryRule::DrawReplacement { rule: DrawReplacementRule::WinEmptyLibrary }`
/// (e.g. Laboratory Maniac).
#[allow(dead_code)]
pub fn has_win_empty_library(state: &State, catalog: &Catalog, seat: SeatId) -> bool {
    checked_win_empty_library(state, catalog, seat).unwrap_or(false)
}

fn checked_win_empty_library(state: &State, catalog: &Catalog, seat: SeatId) -> Result<bool, EventError> {
    Ok(active_battlefield_draw_rules(state, catalog, seat)?.contains(&DrawReplacementRule::WinEmptyLibrary))
}

/// Returns legal dredge replacement options `(graveyard_card, mill_count)` for
/// `seat` from cards currently in `seat`'s graveyard whose `Dredge` rule passes
/// `can_apply_dredge`.
#[allow(dead_code)]
pub fn available_dredge_options(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Vec<(ObjectRef, u32)> {
    if !matches!(draw_is_limited(state, catalog, seat), Ok(false)) {
        return Vec::new();
    }
    if !state.player(seat).is_ok_and(|player| player.in_game) {
        return Vec::new();
    }
    let mut options = Vec::new();
    for &object_id in state.objects_in(seat, Zone::Graveyard) {
        let Some(card) = state.card(object_id) else {
            continue;
        };
        let reference = card.reference();
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        for rule in definition.entry_rules() {
            let EntryRule::DrawReplacement {
                rule: DrawReplacementRule::Dredge { mill_count },
            } = rule
            else {
                continue;
            };
            if can_apply_dredge(state, seat, reference, *mill_count) {
                options.push((reference, *mill_count));
            }
        }
    }
    options
}

/// Applies all active controlled battlefield `MultiplyDraws` replacements to
/// `base_amount`, returning `base_amount` unchanged when none are active.
#[allow(dead_code)]
pub fn effective_draw_amount(
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    base_amount: u32,
) -> Result<u32, EventError> {
    let multipliers = checked_draw_multipliers(state, catalog, seat)?;
    if multipliers.is_empty() {
        return Ok(base_amount);
    }
    multiply_draw_amount(state, seat, base_amount, &multipliers)
}

/// Non-breaking replacement-aware sibling of `commit_draw_one` that consults
/// live battlefield/graveyard `EntryRule::DrawReplacement` rules:
/// - If `dredge_source` is provided, verifies it is in `available_dredge_options`
///   and delegates to `commit_dredge_draw` (leaving any prepared draw `draft`
///   uncommitted).
/// - If the library is empty (`draft.is_none()`) and `has_win_empty_library`
///   holds, delegates to `commit_win_empty_library` instead of marking
///   `attempted_empty_draw`.
/// - Otherwise delegates to `commit_draw_one` unchanged.
#[allow(dead_code)]
pub fn commit_draw_one_with_replacements(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: DrawMode,
    draft: Option<ZoneDraft>,
    cause: Option<EventId>,
    dredge_source: Option<ObjectRef>,
) -> Result<DrawWithReplacementResult, EventError> {
    draw_with_replacements(state, catalog, seat, mode, draft, cause, dredge_source, false)
}

pub(crate) fn commit_draw_with_miracle_window(
    state: &mut State, catalog: &Catalog, seat: SeatId,
    draft: Option<ZoneDraft>, cause: Option<EventId>,
) -> Result<DrawWithReplacementResult, EventError> {
    draw_with_replacements(state, catalog, seat, DrawMode::DuringPlay, draft, cause, None, true)
}

fn draw_with_replacements(
    state: &mut State, catalog: &Catalog, seat: SeatId, mode: DrawMode,
    draft: Option<ZoneDraft>, cause: Option<EventId>, dredge_source: Option<ObjectRef>, miracle_window: bool,
) -> Result<DrawWithReplacementResult, EventError> {
    if mode == DrawMode::DuringPlay && draw_is_limited(state, catalog, seat)? {
        return Ok(DrawWithReplacementResult::Draw(DrawResult::Prohibited));
    }
    if mode == DrawMode::DuringPlay && exile_turn_draw(state, catalog, seat)? {
        if dredge_source.is_some() || draft.as_ref().is_some_and(|d| d.options().cause != cause) {
            return Err(EventError::Invalid("draw exile has an unrelated payment or cause"));
        }
        return commit_turn_exile(state, catalog, seat, draft).map(DrawWithReplacementResult::Draw);
    }
    let current = requested_draw(state, seat)?;
    if draft.is_none() && current.is_some() {
        return Err(EventError::Invalid(
            "empty draw still has a live library top",
        ));
    }
    if draft.is_some() && current.is_none() {
        return Err(EventError::Invalid(
            "prepared draw lost its library top",
        ));
    }
    if let Some(source) = dredge_source {
        let Some((_, mill_count)) = available_dredge_options(state, catalog, seat)
            .into_iter()
            .find(|(candidate, _)| *candidate == source)
        else {
            return Err(EventError::Invalid(
                "dredge source is not legally available in the drawing player's graveyard",
            ));
        };
        return commit_dredge_draw(state, catalog, seat, source, mill_count, cause)
            .map(DrawWithReplacementResult::Replaced);
    }
    if draft.is_none() && checked_win_empty_library(state, catalog, seat)? {
        return commit_win_empty_library(state, catalog, seat, cause)
            .map(DrawWithReplacementResult::Replaced);
    }
    commit_draw_one_window(state, catalog, seat, mode, draft, miracle_window)
        .map(DrawWithReplacementResult::Draw)
}

/// Returns whether `seat` is currently in their own draw step.
pub fn is_own_draw_step(state: &State, seat: SeatId) -> bool {
    let actual = turn(state);
    actual.number != 0 && actual.step == Step::Draw && actual.active == seat
}

/// Returns how many committed draws `seat` has already taken during their own
/// draw step on the current turn.
pub fn own_draw_step_draws_this_turn(state: &State, seat: SeatId) -> u32 {
    let current_turn = turn(state).number;
    if current_turn == 0 {
        return 0;
    }
    super::journal(state)
        .iter()
        .filter_map(|row| match row.kind {
            EventKind::CardDrawn {
                seat: drawn_seat,
                facts: Some(facts),
            } if drawn_seat == seat
                && facts.turn == current_turn
                && facts.own_step_ordinal.is_some() =>
            {
                facts.own_step_ordinal
            }
            _ => None,
        })
        .max()
        .unwrap_or(0)
}

/// A second draw step in the same turn has its own first-draw exemption.
/// Keep the saved turn-wide ordinal unchanged; use the actual step stamp.
fn first_draw_in_current_draw_step(state: &State, seat: SeatId) -> bool {
    first_draw_before_attempts(state, seat, 0)
}

/// Only successful draws from the current leg may be discounted on restore.
/// The turn-wide ordinal includes prior draw steps, so use it only on legacy journals.
fn first_draw_before_attempts(state: &State, seat: SeatId, drawn: usize) -> bool {
    if !is_own_draw_step(state, seat) {
        return false;
    }
    if !super::has_event_time(state) {
        return own_draw_step_draws_this_turn(state, seat) as usize == drawn;
    }
    super::journal(state).iter().rev().filter(|row| {
        matches!(row.kind, EventKind::CardDrawn { seat: drawer, facts: Some(facts) }
            if drawer == seat && facts.turn == state.turn_sequence()
                && facts.own_step_ordinal.is_some())
            && super::event_time(state, row.id).is_some_and(|stamp|
                stamp.step_occurrence == state.scheduler.step_occurrence)
    }).take(drawn.saturating_add(1)).count() == drawn
}

/// Evaluate the first-draw exception against the draw's actual receipt, including extra draw steps.
pub(super) fn is_draw_beyond_first_own_step(
    state: &State, drawer: SeatId, event: EventId,
) -> bool {
    let Some(time) = super::event_time(state, event) else { return false };
    if time.step != Step::Draw || time.active_player != Some(drawer) {
        return time.turn_sequence != 0;
    }
    super::journal(state).iter().take_while(|row| row.id < event).any(|row| {
        matches!(row.kind, EventKind::CardDrawn { seat, facts: Some(_) } if seat == drawer)
            && super::event_time(state, row.id).is_some_and(|prior| {
                prior.turn_sequence == time.turn_sequence && prior.step_occurrence == time.step_occurrence
            })
    })
}

/// Applies all `DrawReplacementSpec::MultiplyDraws` entries in order to
/// `base_amount`, honoring `after_first_in_own_draw_step` against the live turn
/// and committed `CardDrawn` history.
pub fn multiply_draw_amount(
    state: &State,
    seat: SeatId,
    base_amount: u32,
    specs: &[DrawReplacementSpec],
) -> Result<u32, EventError> {
    let skip_first = first_draw_in_current_draw_step(state, seat);
    multiply_from_first_draw(base_amount, specs, skip_first)
}

/// Revalidate the amount at the start of this player's leg, before any of
/// its successful attempts advanced the first-draw exemption.
pub(crate) fn effective_draw_amount_before_attempts(
    state: &State, catalog: &Catalog, seat: SeatId, base_amount: u32, drawn: usize,
) -> Result<u32, EventError> {
    let specs = checked_draw_multipliers(state, catalog, seat)?;
    let skip_first = first_draw_before_attempts(state, seat, drawn);
    multiply_from_first_draw(base_amount, &specs, skip_first)
}

fn multiply_from_first_draw(
    base_amount: u32, specs: &[DrawReplacementSpec], skip_first: bool,
) -> Result<u32, EventError> {
    let mut total = base_amount;
    for &spec in specs {
        spec.validate()?;
        let DrawReplacementSpec::MultiplyDraws {
            factor,
            after_first_in_own_draw_step,
        } = spec
        else {
            continue;
        };
        if total == 0 {
            break;
        }
        total = if after_first_in_own_draw_step && skip_first {
            let multiplied = (total - 1)
                .checked_mul(factor)
                .ok_or(EventError::Invalid("draw multiplier overflow"))?;
            1u32.checked_add(multiplied)
                .ok_or(EventError::Invalid("draw multiplier overflow"))?
        } else {
            total
                .checked_mul(factor)
                .ok_or(EventError::Invalid("draw multiplier overflow"))?
        };
    }
    Ok(total)
}

/// True when `source` can legally replace one draw by `seat` using dredge
/// `mill_count` (CR 702.52a): `seat` is live, `mill_count > 0`, `source` is in
/// `seat`'s graveyard, and `seat`'s library has at least `mill_count` cards.
pub fn can_apply_dredge(state: &State, seat: SeatId, source: ObjectRef, mill_count: u32) -> bool {
    if mill_count == 0 || !state.player(seat).is_ok_and(|player| player.in_game) {
        return false;
    }
    let in_own_graveyard = state
        .object(source)
        .is_ok_and(|card| card.owner == seat && card.zone == Zone::Graveyard);
    in_own_graveyard && state.objects_in(seat, Zone::Library).len() >= mill_count as usize
}

/// Replace one draw by `seat` with dredge `mill_count` (CR 702.52a): mills
/// `mill_count` cards from the top of `seat`'s library to graveyard and returns
/// `source` from graveyard to hand, skipping `EventKind::CardDrawn`.
pub fn commit_dredge_draw(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    source: ObjectRef,
    mill_count: u32,
    cause: Option<EventId>,
) -> Result<DrawReplacementOutcome, EventError> {
    DrawReplacementSpec::Dredge { mill_count }.validate()?;
    require_live_seat(state, seat, "dredge recipient is not live")?;
    if let Some(event) = cause {
        require_nonzero_event(event, "dredge replacement has an invalid cause event")?;
    }
    let source_card = state.object(source)?;
    if source_card.owner != seat || source_card.zone != Zone::Graveyard {
        return Err(EventError::Invalid(
            "dredge source must be in the drawing player's graveyard",
        ));
    }
    let mill_targets = state.scry_candidates(seat, mill_count as usize)?;
    if mill_targets.len() != mill_count as usize {
        return Err(EventError::Invalid(
            "dredge requires enough cards in the affected library",
        ));
    }
    let mill_proposals = mill_targets
        .into_iter()
        .map(|object| ZoneProposal::for_object(state, object, Zone::Graveyard, None))
        .collect::<Result<Vec<_>, _>>()?;
    let ZoneProgress::Complete(mill_draft) = prepare_zone_with_options(
        state,
        catalog,
        mill_proposals,
        ZoneOptions {
            cause,
            ..ZoneOptions::default()
        },
    )?
    else {
        return Err(EventError::Unsupported(
            "dredge mill requires an unrepresented replacement choice",
        ));
    };
    let milled = commit_zone_change_with_demands(state, catalog, mill_draft, BTreeMap::new())?;

    let return_proposal = ZoneProposal::for_object(state, source, Zone::Hand, None)?;
    if return_proposal.origin != Zone::Graveyard || return_proposal.owner != seat {
        return Err(EventError::Invalid(
            "dredge source left the drawing player's graveyard before return",
        ));
    }
    let ZoneProgress::Complete(return_draft) = prepare_zone_with_options(
        state,
        catalog,
        vec![return_proposal],
        ZoneOptions {
            cause,
            ..ZoneOptions::default()
        },
    )?
    else {
        return Err(EventError::Unsupported(
            "dredge return requires an unrepresented replacement choice",
        ));
    };
    let mut returned_batch = commit_zone_change_with_demands(
        state,
        catalog,
        return_draft,
        BTreeMap::from([(source, DepartureDemand::default())]),
    )?;
    let returned = returned_batch
        .pop()
        .ok_or(EventError::Invalid("dredge return has no actual arrival"))?;
    Ok(DrawReplacementOutcome::Dredged { milled, returned })
}

/// Replace one draw from an empty library with winning the game, recording
/// `GameResult::Winner(seat)` and emitting `SchedulerEvent::GameEnded` without
/// marking `attempted_empty_draw` or emitting `EventKind::CardDrawn`.
pub fn commit_win_empty_library(
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<DrawReplacementOutcome, EventError> {
    require_live_seat(state, seat, "empty-library win recipient is not live")?;
    if let Some(event) = cause {
        require_nonzero_event(event, "empty-library win has an invalid cause event")?;
    }
    if state.result().is_some() {
        return Err(EventError::Invalid("game already has a committed result"));
    }
    if state.top_of_library(seat).is_some() {
        return Err(EventError::Invalid(
            "empty-library win requires an empty library",
        ));
    }
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    if crate::game::layers::match_outcome_prohibited(&read, seat, true)
        .map_err(EventError::Dependency)?
    {
        return Ok(DrawReplacementOutcome::WinProhibited);
    }
    let result = GameResult::Winner(seat);
    state.set_result(result);
    super::reveal_foretold_cards(state, None)?;
    crate::game::actions::disguise::reveal_current(state, None)?;
    let kind = EventKind::Scheduler(SchedulerEvent::GameEnded { result });
    let event = match cause {
        Some(cause) => super::emit_caused(state, cause, kind)?,
        None => super::emit(state, kind)?,
    };
    Ok(DrawReplacementOutcome::WonEmptyLibrary {
        winner: seat,
        event,
    })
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

    fn fixture_creature_def(id: &str) -> crate::game::artifacts::CardDefinition {
        crate::game::artifacts::CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Draw Replacement Test Creature".into(),
            card_types: vec![crate::game::artifacts::CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{id}:spell"),
                crate::game::artifacts::AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn fixture_draw_state(
        card_id: &str,
        cards: Vec<crate::game::state::FixtureCard>,
    ) -> (Catalog, State) {
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![fixture_creature_def(card_id)])
                .unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "draw-replacement-spec-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    crate::game::state::FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn draw_replacement_spec_validation_and_serde() {
        let dredge = DrawReplacementSpec::Dredge { mill_count: 3 };
        assert!(dredge.validate().is_ok());
        assert!(dredge.replaces_draw());
        assert_eq!(
            dredge.replacement_kind(),
            Some(DrawReplacementKind::DredgeMill)
        );
        assert!(DrawReplacementSpec::Dredge { mill_count: 0 }.validate().is_err());

        let mult = DrawReplacementSpec::MultiplyDraws {
            factor: 2,
            after_first_in_own_draw_step: true,
        };
        assert!(mult.validate().is_ok());
        assert!(!mult.replaces_draw());
        assert_eq!(mult.replacement_kind(), None);
        assert!(
            DrawReplacementSpec::MultiplyDraws {
                factor: 0,
                after_first_in_own_draw_step: false,
            }
            .validate()
            .is_err()
        );

        let win = DrawReplacementSpec::WinEmptyLibrary;
        assert!(win.validate().is_ok());
        assert!(win.replaces_draw());
        assert_eq!(win.replacement_kind(), None);

        let roundtrip: DrawReplacementSpec =
            serde_json::from_value(serde_json::to_value(mult).unwrap()).unwrap();
        assert_eq!(roundtrip, mult);
    }

    #[test]
    fn dredge_skips_card_drawn_mills_n_and_returns_card() {
        let [alice] = [SeatId(0)];
        let card_id = "00000000-0000-0000-0000-000000000701";
        let mk = |zone: Zone| crate::game::state::FixtureCard {
            definition: card_id.into(),
            owner: alice,
            controller: alice,
            zone,
            tapped: false,
            commander: false,
        };
        let (catalog, mut state) = fixture_draw_state(
            card_id,
            vec![
                mk(Zone::Graveyard),
                mk(Zone::Library),
                mk(Zone::Library),
                mk(Zone::Library),
            ],
        );
        let dredge_source = state
            .card(state.objects_in(alice, Zone::Graveyard)[0])
            .unwrap()
            .reference();

        // Library has 3 cards: dredge 4 fails closed without mutating zones.
        assert!(!can_apply_dredge(&state, alice, dredge_source, 4));
        assert!(commit_dredge_draw(&mut state, &catalog, alice, dredge_source, 4, None).is_err());
        assert_eq!(state.objects_in(alice, Zone::Library).len(), 3);
        assert_eq!(state.objects_in(alice, Zone::Graveyard).len(), 1);
        assert_eq!(state.objects_in(alice, Zone::Hand).len(), 0);

        // Dredge 3 succeeds: mills 3, returns source to hand, emits no CardDrawn.
        assert!(can_apply_dredge(&state, alice, dredge_source, 3));
        let outcome =
            commit_dredge_draw(&mut state, &catalog, alice, dredge_source, 3, None).unwrap();
        match outcome {
            DrawReplacementOutcome::Dredged { milled, returned } => {
                assert_eq!(milled.len(), 3);
                assert!(milled.iter().all(|a| a.destination == Zone::Graveyard));
                assert_eq!(returned.previous, dredge_source);
                assert_eq!(returned.destination, Zone::Hand);
            }
            other => panic!("expected Dredged outcome, got {other:?}"),
        }
        assert_eq!(state.objects_in(alice, Zone::Library).len(), 0);
        assert_eq!(state.objects_in(alice, Zone::Graveyard).len(), 3);
        assert_eq!(state.objects_in(alice, Zone::Hand).len(), 1);
        assert!(
            !super::super::journal(&state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
        validate_draw_history(&state).unwrap();
    }

    #[test]
    fn multiply_draws_respects_factor_and_after_first_in_own_draw_step() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let card_id = "00000000-0000-0000-0000-000000000702";
        let mk = |zone: Zone| crate::game::state::FixtureCard {
            definition: card_id.into(),
            owner: alice,
            controller: alice,
            zone,
            tapped: false,
            commander: false,
        };
        let (catalog, mut state) =
            fixture_draw_state(card_id, vec![mk(Zone::Library), mk(Zone::Library)]);
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::Draw;

        let always_double = [DrawReplacementSpec::MultiplyDraws {
            factor: 2,
            after_first_in_own_draw_step: false,
        }];
        let after_first = [DrawReplacementSpec::MultiplyDraws {
            factor: 2,
            after_first_in_own_draw_step: true,
        }];

        // Unconditional factor=2 always doubles every draw.
        assert_eq!(multiply_draw_amount(&state, alice, 1, &always_double).unwrap(), 2);
        assert_eq!(multiply_draw_amount(&state, alice, 3, &always_double).unwrap(), 6);

        // First draw in own draw step is skipped; subsequent draws in a batch multiply.
        assert!(is_own_draw_step(&state, alice));
        assert!(!is_own_draw_step(&state, bob));
        assert_eq!(own_draw_step_draws_this_turn(&state, alice), 0);
        assert_eq!(multiply_draw_amount(&state, alice, 1, &after_first).unwrap(), 1);
        assert_eq!(multiply_draw_amount(&state, alice, 2, &after_first).unwrap(), 3);
        assert_eq!(multiply_draw_amount(&state, alice, 3, &after_first).unwrap(), 5);

        // Outside the seat's own draw step, even the first draw multiplies.
        assert_eq!(multiply_draw_amount(&state, bob, 1, &after_first).unwrap(), 2);

        // Stacking two after-first doublers: 1 -> 1; 2 -> 3 -> 5.
        let stacked = [after_first[0], after_first[0]];
        assert_eq!(multiply_draw_amount(&state, alice, 1, &stacked).unwrap(), 1);
        assert_eq!(multiply_draw_amount(&state, alice, 2, &stacked).unwrap(), 5);

        // After committing the first draw in Alice's own draw step, draw #2 doubles.
        let draft = match prepare_draw_one(&state, &catalog, alice, None).unwrap() {
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            other => panic!("expected complete draw draft, got {other:?}"),
        };
        assert!(matches!(
            commit_draw_one(&mut state, &catalog, alice, DrawMode::DuringPlay, draft).unwrap(),
            DrawResult::Drawn { .. }
        ));
        assert_eq!(own_draw_step_draws_this_turn(&state, alice), 1);
        assert_eq!(multiply_draw_amount(&state, alice, 1, &after_first).unwrap(), 2);

        // Overflow fails closed.
        assert!(
            multiply_draw_amount(
                &state,
                alice,
                u32::MAX,
                &[DrawReplacementSpec::MultiplyDraws {
                    factor: 2,
                    after_first_in_own_draw_step: false,
                }],
            )
            .is_err()
        );
    }

    #[test]
    fn first_draw_exemption_restarts_for_a_second_draw_step() {
        let id = "00000000-0000-0000-0000-000000000720";
        let seat = SeatId(0);
        let multiplier = "00000000-0000-0000-0000-000000000721";
        let card = |definition: &str, zone| crate::game::state::FixtureCard {
            definition: definition.into(), owner: seat, controller: seat, zone,
            tapped: false, commander: false,
        };
        let (catalog, mut state) = fixture_multi_state(
            vec![
                fixture_creature_def(id),
                fixture_draw_rule_def(multiplier, DrawReplacementRule::MultiplyDraws {
                    factor: 2, after_first_in_own_draw_step: true,
                }),
            ],
            vec![card(multiplier, Zone::Battlefield), card(id, Zone::Library), card(id, Zone::Library)],
        );
        if !super::super::has_event_time(&state) {
            super::super::enable_event_time(&mut state).unwrap();
        }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = seat;
        state.scheduler.turn.step = Step::Draw;
        state.scheduler.step_occurrence = 2;
        assert!(first_draw_in_current_draw_step(&state, seat));
        assert!(!first_draw_in_current_draw_step(&state, SeatId(1)));
        let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
            prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("missing draw") };
        commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
        assert!(!first_draw_in_current_draw_step(&state, seat));
        state.scheduler.step_occurrence = 3;
        assert!(first_draw_in_current_draw_step(&state, seat));
        assert_eq!(own_draw_step_draws_this_turn(&state, seat), 1);
        assert_eq!(effective_draw_amount(&state, &catalog, seat, 2).unwrap(), 3);
        let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
            prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("missing second draw") };
        commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).unwrap();
        assert_eq!(own_draw_step_draws_this_turn(&state, seat), 2);
        assert_eq!(effective_draw_amount(&state, &catalog, seat, 2).unwrap(), 4);
        // Resuming after the first actual draw must recover the original 3 attempts.
        assert_eq!(effective_draw_amount_before_attempts(&state, &catalog, seat, 2, 1).unwrap(), 3);
        assert_eq!(effective_draw_amount_before_attempts(&state, &catalog, seat, 2, 0).unwrap(), 4);
    }

    #[test]
    fn win_empty_library_records_winner_and_rejects_non_empty() {
        let [alice] = [SeatId(0)];
        let card_id = "00000000-0000-0000-0000-000000000703";
        let (catalog, mut non_empty) = fixture_draw_state(
            card_id,
            vec![crate::game::state::FixtureCard {
                definition: card_id.into(),
                owner: alice,
                controller: alice,
                zone: Zone::Library,
                tapped: false,
                commander: false,
            }],
        );
        assert!(commit_win_empty_library(&mut non_empty, &catalog, alice, None).is_err());
        assert_eq!(non_empty.result(), None);

        let (_empty_catalog, mut state) = fixture_draw_state(card_id, Vec::new());
        let outcome = commit_win_empty_library(&mut state, &_empty_catalog, alice, None).unwrap();
        let event = match outcome {
            DrawReplacementOutcome::WonEmptyLibrary { winner, event } => {
                assert_eq!(winner, alice);
                event
            }
            other => panic!("expected WonEmptyLibrary outcome, got {other:?}"),
        };
        assert_eq!(state.result(), Some(GameResult::Winner(alice)));
        assert!(!state.player(alice).unwrap().attempted_empty_draw);
        assert!(matches!(
            super::super::event_at(&state, event).map(|row| &row.kind),
            Some(EventKind::Scheduler(SchedulerEvent::GameEnded {
                result: GameResult::Winner(seat),
            })) if *seat == alice
        ));
        assert!(
            !super::super::journal(&state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
        state.validate(&catalog).unwrap();

        // A second empty-library win fails closed once the game has ended.
        assert!(commit_win_empty_library(&mut state, &_empty_catalog, alice, None).is_err());
    }

    fn fixture_draw_rule_def(
        id: &str,
        rule: DrawReplacementRule,
    ) -> crate::game::artifacts::CardDefinition {
        let mut def = fixture_creature_def(id);
        def.abilities.push(crate::game::artifacts::fixture_ability(
            format!("{id}:draw-replacement"),
            crate::game::artifacts::AbilityKind::Entry {
                rule: EntryRule::DrawReplacement { rule },
            },
            vec![],
            vec![],
        ));
        def
    }

    fn fixture_multi_state(
        defs: Vec<crate::game::artifacts::CardDefinition>,
        cards: Vec<crate::game::state::FixtureCard>,
    ) -> (Catalog, State) {
        let catalog = crate::game::artifacts::fixture_catalog_v6(defs).unwrap();
        let state = State::from_fixture(
            &catalog,
            crate::game::state::Fixture {
                game_id: "draw-replacement-discovery-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    crate::game::state::FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards,
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn draw_exile_is_one_attempt_and_grants_only_current_turn_play() {
        use crate::game::state::FixtureCard;
        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000719";
        let mk = |zone| FixtureCard {
            definition: id.into(), owner: seat, controller: seat, zone, tapped: false, commander: false,
        };
        for size in 0..=3 {
            let cards = std::iter::once(mk(Zone::Battlefield))
                .chain((0..size).map(|_| mk(Zone::Library))).collect();
            let (catalog, mut state) = fixture_multi_state(
                vec![fixture_draw_rule_def(id, DrawReplacementRule::ExileTopTwoForTurnPlay)], cards,
            );
            if !super::super::has_event_time(&state) {
                super::super::enable_event_time(&mut state).unwrap();
            }
            state.scheduler.turn.number = 1;
            state.scheduler.turn.active = seat;
            state.scheduler.turn.step = Step::Draw;
            let draft = match prepare_draw_one(&state, &catalog, seat, None).unwrap() {
                DrawProgress::Empty => None,
                DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
                _ => panic!("unexpected exile hold"),
            };
            if size > 0 {
                assert!(commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, None).is_err());
                assert_eq!(state.objects_in(seat, Zone::Library).len(), size);
            }
            assert!(matches!(commit_draw_one_with_replacements(
                &mut state, &catalog, seat, DrawMode::DuringPlay, draft, None, None,
            ).unwrap(), DrawWithReplacementResult::Draw(DrawResult::ExiledForTurn)));
            assert!(!state.player(seat).unwrap().attempted_empty_draw);
            assert!(state.objects_in(seat, Zone::Hand).is_empty());
            assert_eq!(state.objects_in(seat, Zone::Exile).len(), size.min(2));
            assert_eq!(state.play_permission_sources(seat).count(), size.min(2));
            assert_eq!(state.play_permission_sources(SeatId(1)).count(), 0);
            assert_eq!(own_draw_step_draws_this_turn(&state, seat), 0);
            state.expire_play_permissions_at_cleanup(seat, 0);
            assert_eq!(state.play_permission_sources(seat).count(), 0);
        }
    }

    #[test]
    fn draw_exile_rejects_competing_replacement_and_stale_provider_before_movement() {
        let seat = SeatId(0);
        let id = "00000000-0000-0000-0000-000000000721";
        let other = "00000000-0000-0000-0000-000000000722";
        let card = |name: &str, zone| crate::game::state::FixtureCard {
            definition: name.to_owned(), owner: seat, controller: seat, zone,
            tapped: false, commander: false,
        };
        let (catalog, mut state) = fixture_multi_state(
            vec![
                fixture_draw_rule_def(id, DrawReplacementRule::ExileTopTwoForTurnPlay),
                fixture_draw_rule_def(other, DrawReplacementRule::MultiplyDraws {
                    factor: 2, after_first_in_own_draw_step: false,
                }),
            ],
            vec![card(id, Zone::Battlefield), card(other, Zone::Battlefield), card(id, Zone::Library)],
        );
        if !super::super::has_event_time(&state) {
            super::super::enable_event_time(&mut state).unwrap();
        }
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = seat;
        state.scheduler.turn.step = Step::Draw;
        assert!(matches!(prepare_draw_one(&state, &catalog, seat, None), Err(EventError::Unsupported(_))));
        let multiplier = state.battlefield().find(|card| card.definition == other).unwrap().reference();
        state.object_mut(multiplier).unwrap().phased_out = true;
        let DrawProgress::Zone(ZoneProgress::Complete(draft)) =
            prepare_draw_one(&state, &catalog, seat, None).unwrap() else { panic!("missing exile") };
        let provider = state.battlefield().find(|card| card.definition == id).unwrap().reference();
        state.object_mut(provider).unwrap().phased_out = true;
        assert!(commit_draw_one(&mut state, &catalog, seat, DrawMode::DuringPlay, Some(draft)).is_err());
        assert_eq!(state.objects_in(seat, Zone::Library).len(), 1);
        assert!(state.objects_in(seat, Zone::Exile).is_empty());
        assert!(state.objects_in(seat, Zone::Hand).is_empty());
    }

    #[test]
    fn discovery_helpers_filter_live_battlefield_and_graveyard_sources() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let plain_id = "00000000-0000-0000-0000-000000000710";
        let mult_id = "00000000-0000-0000-0000-000000000711";
        let win_id = "00000000-0000-0000-0000-000000000712";
        let dredge_2_id = "00000000-0000-0000-0000-000000000713";
        let dredge_4_id = "00000000-0000-0000-0000-000000000714";
        let defs = vec![
            fixture_creature_def(plain_id),
            fixture_draw_rule_def(
                mult_id,
                DrawReplacementRule::MultiplyDraws {
                    factor: 2,
                    after_first_in_own_draw_step: true,
                },
            ),
            fixture_draw_rule_def(win_id, DrawReplacementRule::WinEmptyLibrary),
            fixture_draw_rule_def(dredge_2_id, DrawReplacementRule::Dredge { mill_count: 2 }),
            fixture_draw_rule_def(dredge_4_id, DrawReplacementRule::Dredge { mill_count: 4 }),
        ];
        let mk = |def: &str, owner: SeatId, controller: SeatId, zone: Zone| {
            crate::game::state::FixtureCard {
                definition: def.into(),
                owner,
                controller,
                zone,
                tapped: false,
                commander: false,
            }
        };
        let (catalog, mut state) = fixture_multi_state(
            defs,
            vec![
                mk(mult_id, alice, alice, Zone::Battlefield),
                mk(win_id, bob, alice, Zone::Battlefield),
                mk(dredge_2_id, alice, alice, Zone::Graveyard),
                mk(dredge_4_id, alice, alice, Zone::Graveyard),
                mk(plain_id, alice, alice, Zone::Library),
                mk(plain_id, alice, alice, Zone::Library),
                mk(plain_id, alice, alice, Zone::Library),
            ],
        );
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = alice;
        state.scheduler.turn.step = Step::Draw;

        // Controlled multiplier & Lab Man (even owned by Bob) apply to Alice, not Bob.
        assert_eq!(
            active_draw_multipliers(&state, &catalog, alice),
            vec![DrawReplacementSpec::MultiplyDraws {
                factor: 2,
                after_first_in_own_draw_step: true,
            }]
        );
        assert!(active_draw_multipliers(&state, &catalog, bob).is_empty());
        assert_eq!(effective_draw_amount(&state, &catalog, alice, 2).unwrap(), 3);
        assert_eq!(effective_draw_amount(&state, &catalog, bob, 2).unwrap(), 2);
        assert!(has_win_empty_library(&state, &catalog, alice));
        assert!(!has_win_empty_library(&state, &catalog, bob));

        // Only dredge 2 fits in a 3-card library.
        let dredge_2_ref = state
            .objects_in(alice, Zone::Graveyard)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|card| card.definition == dredge_2_id)
            .unwrap()
            .reference();
        assert_eq!(
            available_dredge_options(&state, &catalog, alice),
            vec![(dredge_2_ref, 2)]
        );
        assert!(available_dredge_options(&state, &catalog, bob).is_empty());

        // Phased-out and face-down permanents do not apply.
        let mult_ref = state
            .objects_in(alice, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|card| card.definition == mult_id)
            .unwrap()
            .reference();
        let win_ref = state
            .objects_in(alice, Zone::Battlefield)
            .iter()
            .filter_map(|&id| state.card(id))
            .find(|card| card.definition == win_id)
            .unwrap()
            .reference();
        state.object_mut(mult_ref).unwrap().phased_out = true;
        state.object_mut(win_ref).unwrap().face_down = true;
        assert!(active_draw_multipliers(&state, &catalog, alice).is_empty());
        assert!(!has_win_empty_library(&state, &catalog, alice));
    }

    #[test]
    fn commit_draw_one_with_replacements_handles_win_empty_and_dredge() {
        let [alice] = [SeatId(0)];
        let plain_id = "00000000-0000-0000-0000-000000000720";
        let win_id = "00000000-0000-0000-0000-000000000721";
        let dredge_id = "00000000-0000-0000-0000-000000000722";
        let mk = |def: &str, zone: Zone| crate::game::state::FixtureCard {
            definition: def.into(),
            owner: alice,
            controller: alice,
            zone,
            tapped: false,
            commander: false,
        };

        // Empty library with WinEmptyLibrary wins instead of marking attempted_empty_draw.
        let (win_catalog, mut win_state) = fixture_multi_state(
            vec![fixture_draw_rule_def(win_id, DrawReplacementRule::WinEmptyLibrary)],
            vec![mk(win_id, Zone::Battlefield)],
        );
        match commit_draw_one_with_replacements(
            &mut win_state,
            &win_catalog,
            alice,
            DrawMode::DuringPlay,
            None,
            None,
            None,
        )
        .unwrap()
        {
            DrawWithReplacementResult::Replaced(DrawReplacementOutcome::WonEmptyLibrary {
                winner,
                ..
            }) => assert_eq!(winner, alice),
            other => panic!("expected WonEmptyLibrary replacement, got {other:?}"),
        }
        assert_eq!(win_state.result(), Some(GameResult::Winner(alice)));
        assert!(!win_state.player(alice).unwrap().attempted_empty_draw);

        // Empty library without WinEmptyLibrary marks attempted_empty_draw as before.
        let (plain_catalog, mut empty_state) =
            fixture_multi_state(vec![fixture_creature_def(plain_id)], Vec::new());
        assert_eq!(
            commit_draw_one_with_replacements(
                &mut empty_state,
                &plain_catalog,
                alice,
                DrawMode::DuringPlay,
                None,
                None,
                None,
            )
            .unwrap(),
            DrawWithReplacementResult::Draw(DrawResult::Empty)
        );
        assert!(empty_state.player(alice).unwrap().attempted_empty_draw);

        // Live dredge option replaces a prepared draw without emitting CardDrawn.
        let (dredge_catalog, mut dredge_state) = fixture_multi_state(
            vec![
                fixture_creature_def(plain_id),
                fixture_draw_rule_def(dredge_id, DrawReplacementRule::Dredge { mill_count: 2 }),
            ],
            vec![
                mk(dredge_id, Zone::Graveyard),
                mk(plain_id, Zone::Library),
                mk(plain_id, Zone::Library),
            ],
        );
        let dredge_ref = dredge_state
            .card(dredge_state.objects_in(alice, Zone::Graveyard)[0])
            .unwrap()
            .reference();
        let draft = match prepare_draw_one(&dredge_state, &dredge_catalog, alice, None).unwrap() {
            DrawProgress::Zone(ZoneProgress::Complete(draft)) => Some(draft),
            other => panic!("expected complete draw draft, got {other:?}"),
        };
        match commit_draw_one_with_replacements(
            &mut dredge_state,
            &dredge_catalog,
            alice,
            DrawMode::DuringPlay,
            draft,
            None,
            Some(dredge_ref),
        )
        .unwrap()
        {
            DrawWithReplacementResult::Replaced(DrawReplacementOutcome::Dredged {
                milled,
                returned,
            }) => {
                assert_eq!(milled.len(), 2);
                assert_eq!(returned.previous, dredge_ref);
                assert_eq!(returned.destination, Zone::Hand);
            }
            other => panic!("expected Dredged replacement, got {other:?}"),
        }
        assert!(
            !super::super::journal(&dredge_state)
                .iter()
                .any(|row| matches!(row.kind, EventKind::CardDrawn { .. }))
        );
        validate_draw_history(&dredge_state).unwrap();
    }
}
