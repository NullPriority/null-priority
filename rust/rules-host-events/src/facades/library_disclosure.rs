//! Host-bound facade wrappers for `events::library_disclosure`.

use np_rules_events_departures::events::library_disclosure::FaceUpExileProof;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::zone::ZoneArrival;
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State,
};
use np_rules_state_data::wire::Error;

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
pub fn shuffle_library_for_effect<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<EventId, EventError> {
    np_rules_events_departures::events::library_disclosure::shuffle_library_for_effect(
        host, state, owner, cause,
    )
}

#[inline]
pub fn shuffle_library_below_selection<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
    top: &[ObjectRef],
) -> Result<EventId, EventError> {
    np_rules_events_departures::events::library_disclosure::shuffle_library_below_selection(
        host, state, owner, cause, top,
    )
}

#[inline]
pub fn reveal_public_library_top_caused<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    owner: SeatId,
    cause: Option<EventId>,
) -> Result<Option<LibraryRevealReceipt>, EventError> {
    np_rules_events_departures::events::library_disclosure::reveal_public_library_top_caused(
        host, state, owner, cause,
    )
}

#[inline]
pub fn reveal_public_library_top<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    owner: SeatId,
    shuffle: EventId,
) -> Result<Option<LibraryRevealReceipt>, EventError> {
    np_rules_events_departures::events::library_disclosure::reveal_public_library_top(
        host, state, owner, shuffle,
    )
}

#[inline]
pub fn publish_effect_discard<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<Option<EventId>, EventError> {
    np_rules_events_departures::events::library_disclosure::publish_effect_discard(
        host, state, catalog, actor, owner, arrivals, cause,
    )
}

#[inline]
pub fn own_graveyard_play_declaration<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    entry: &StackEntry,
) -> Result<EventId, Error> {
    np_rules_events_departures::events::library_disclosure::own_graveyard_play_declaration(
        host, state, entry,
    )
}

#[inline]
pub fn publish_airbend_arrival<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    arrival: &ZoneArrival,
) -> Result<(), EventError> {
    np_rules_events_departures::events::library_disclosure::publish_airbend_arrival(
        host, state, arrival,
    )
}

#[inline]
pub fn publish_attacking_opponent_top<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    actor: SeatId,
    owner: SeatId,
    arrivals: &[ZoneArrival],
    cause: Option<EventId>,
) -> Result<FaceUpExileProof, EventError> {
    np_rules_events_departures::events::library_disclosure::publish_attacking_opponent_top(
        host, state, actor, owner, arrivals, cause,
    )
}

#[inline]
pub fn is_controller_end_step<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    controller: SeatId,
    occurrence: EventId,
) -> bool {
    np_rules_events_departures::events::library_disclosure::is_controller_end_step(
        host, state, controller, occurrence,
    )
}

#[inline]
pub fn publish_end_step_opponent_top<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &mut State,
    actor: SeatId,
    owner: SeatId,
    arrival: &ZoneArrival,
    end_step: EventId,
) -> Result<FaceUpExileProof, EventError> {
    np_rules_events_departures::events::library_disclosure::publish_end_step_opponent_top(
        host, state, actor, owner, arrival, end_step,
    )
}

#[inline]
pub fn face_up_exile_proof_matches<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    event: EventId,
    actor: SeatId,
    object: ObjectRef,
    price: PermittedPlayPrice,
    issued_own_turn: u64,
) -> bool {
    np_rules_events_departures::events::library_disclosure::face_up_exile_proof_matches(
        host,
        state,
        event,
        actor,
        object,
        price,
        issued_own_turn,
    )
}

#[allow(clippy::too_many_arguments)]
#[inline]
pub fn face_up_exile_proof_matches_timing<C: EventsHostCallbacks>(
    host: &EventsAdapter<C>,
    state: &State,
    event: EventId,
    actor: SeatId,
    object: ObjectRef,
    price: PermittedPlayPrice,
    issued_own_turn: u64,
    duration: PlayPermissionDuration,
    issued_turn: Option<u64>,
) -> bool {
    np_rules_events_departures::events::library_disclosure::face_up_exile_proof_matches_timing(
        host,
        state,
        event,
        actor,
        object,
        price,
        issued_own_turn,
        duration,
        issued_turn,
    )
}
