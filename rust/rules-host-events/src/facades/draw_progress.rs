//! Host-bound facade wrappers for `events::draw_progress`.

use np_rules_events_core::subscriptions::DrawMode;
use np_rules_events_domains::draw_progress::{
    DrawProgress, DrawReplacementOutcome, DrawReplacementSpec, DrawResult,
    DrawWithReplacementResult, OpeningDrawReason,
};
use np_rules_events_zones::events::zone::ZoneDraft;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::zone::ZoneContinuation;
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::state::{ObjectRef, SeatId, State};

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
fn to_dom_draw_mode(mode: DrawMode) -> np_rules_events_domains::events::DrawMode {
    match mode {
        DrawMode::Opening => np_rules_events_domains::events::DrawMode::Opening,
        DrawMode::DuringPlay => np_rules_events_domains::events::DrawMode::DuringPlay,
    }
}

#[inline]
fn to_dom_zone_draft(draft: ZoneDraft) -> np_rules_events_domains::events::ZoneDraft {
    np_rules_events_domains::events::ZoneDraft {
        proposals: draft.proposals().to_vec(),
        options: draft.options().clone(),
        source_sacrifice: None,
    }
}

#[inline]
pub fn prepare_draw_one<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<DrawProgress, EventError> {
    np_rules_events_domains::draw_progress::prepare_draw_one(state, catalog, host, seat, cause)
}

#[inline]
pub fn validate_draw_continuation<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
    saved: &ZoneContinuation,
) -> Result<(), EventError> {
    np_rules_events_domains::draw_progress::validate_draw_continuation(
        state, catalog, host, seat, cause, saved,
    )
}

#[inline]
pub fn commit_opening_draw<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    reason: OpeningDrawReason,
) -> Result<DrawResult, EventError> {
    np_rules_events_domains::draw_progress::commit_opening_draw(state, catalog, host, seat, reason)
}

#[inline]
pub fn commit_draw_one<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: DrawMode,
    draft: Option<ZoneDraft>,
) -> Result<DrawResult, EventError> {
    np_rules_events_domains::draw_progress::commit_draw_one(
        state,
        catalog,
        host,
        seat,
        to_dom_draw_mode(mode),
        draft.map(to_dom_zone_draft),
    )
}

#[inline]
pub fn active_draw_multipliers<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Vec<DrawReplacementSpec> {
    np_rules_events_domains::draw_progress::active_draw_multipliers(state, catalog, host, seat)
}

#[inline]
pub fn has_win_empty_library<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> bool {
    np_rules_events_domains::draw_progress::has_win_empty_library(state, catalog, host, seat)
}

#[inline]
pub fn available_dredge_options<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
) -> Vec<(ObjectRef, u32)> {
    np_rules_events_domains::draw_progress::available_dredge_options(state, catalog, host, seat)
}

#[inline]
pub fn effective_draw_amount<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    base_amount: u32,
) -> Result<u32, EventError> {
    np_rules_events_domains::draw_progress::effective_draw_amount(
        state,
        catalog,
        host,
        seat,
        base_amount,
    )
}

#[allow(clippy::too_many_arguments)]
#[inline]
pub fn commit_draw_one_with_replacements<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    mode: DrawMode,
    draft: Option<ZoneDraft>,
    cause: Option<EventId>,
    dredge_source: Option<ObjectRef>,
) -> Result<DrawWithReplacementResult, EventError> {
    np_rules_events_domains::draw_progress::commit_draw_one_with_replacements(
        state,
        catalog,
        host,
        seat,
        to_dom_draw_mode(mode),
        draft.map(to_dom_zone_draft),
        cause,
        dredge_source,
    )
}

#[inline]
pub fn commit_draw_with_miracle_window<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    draft: Option<ZoneDraft>,
    cause: Option<EventId>,
) -> Result<DrawWithReplacementResult, EventError> {
    np_rules_events_domains::draw_progress::commit_draw_with_miracle_window(
        state,
        catalog,
        host,
        seat,
        draft.map(to_dom_zone_draft),
        cause,
    )
}

#[inline]
pub fn effective_draw_amount_before_attempts<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    catalog: &Catalog,
    seat: SeatId,
    base_amount: u32,
    drawn: usize,
) -> Result<u32, EventError> {
    np_rules_events_domains::draw_progress::effective_draw_amount_before_attempts(
        state,
        catalog,
        host,
        seat,
        base_amount,
        drawn,
    )
}

#[inline]
pub fn commit_dredge_draw<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    source: ObjectRef,
    mill_count: u32,
    cause: Option<EventId>,
) -> Result<DrawReplacementOutcome, EventError> {
    np_rules_events_domains::draw_progress::commit_dredge_draw(
        state, catalog, host, seat, source, mill_count, cause,
    )
}

#[inline]
pub fn commit_win_empty_library<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    seat: SeatId,
    cause: Option<EventId>,
) -> Result<DrawReplacementOutcome, EventError> {
    np_rules_events_domains::draw_progress::commit_win_empty_library(
        state, catalog, host, seat, cause,
    )
}
