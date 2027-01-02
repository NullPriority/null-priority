//! Thin shim forwarding to `np_rules_host_events::facades::library_disclosure`.

use super::host_zones::RuntimeEventsZonesHost as H;
use super::{EventError, EventId, ZoneArrival};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use np_rules_host_events::facades::library_disclosure as f;
use np_rules_state_data::state::{PermittedPlayPrice, PlayPermissionDuration};

pub use np_rules_state_data::events::library_disclosure::{ExileFace, LibraryRevealReceipt};
pub use np_rules_events_departures::events::library_disclosure::{
    FaceUpExileProof, LibraryRevealReceiptExt, public_library_top_matches, publish_face_up_exile,
    publish_face_up_exile_with_duration, publish_selected_library_reveal,
    validate_held_public_library_reveal, validate_owner_library_shuffle,
};
pub(super) use np_rules_events_departures::events::library_disclosure::{
    emit_optional_cause, require_live_seat, require_optional_cause,
};
pub(crate) use np_rules_events_departures::events::library_disclosure::{
    discard_receipt, publish_combat_impulse_exile, publish_hand_disclosure,
    publish_opponent_top_for_turn, publish_opponent_top_prefix_until_next_own_turn,
    publish_own_graveyard_permanent_play, validate_held_public_library_reveal_caused,
};

pub fn shuffle_library_for_effect(state: &mut State, owner: SeatId, cause: Option<EventId>) -> Result<EventId, EventError> { f::shuffle_library_for_effect(&H, state, owner, cause) }
pub(crate) fn shuffle_library_below_selection(state: &mut State, owner: SeatId, cause: Option<EventId>, top: &[ObjectRef]) -> Result<EventId, EventError> { f::shuffle_library_below_selection(&H, state, owner, cause, top) }
pub(crate) fn reveal_public_library_top_caused(state: &mut State, owner: SeatId, cause: Option<EventId>) -> Result<Option<LibraryRevealReceipt>, EventError> { f::reveal_public_library_top_caused(&H, state, owner, cause) }
pub fn reveal_public_library_top(state: &mut State, owner: SeatId, shuffle: EventId) -> Result<Option<LibraryRevealReceipt>, EventError> { f::reveal_public_library_top(&H, state, owner, shuffle) }
pub fn publish_effect_discard(state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<Option<EventId>, EventError> { f::publish_effect_discard(&H, state, catalog, actor, owner, arrivals, cause) }
pub(crate) fn own_graveyard_play_declaration(state: &State, entry: &StackEntry) -> Result<EventId, crate::game::wire::Error> { f::own_graveyard_play_declaration(&H, state, entry) }
pub(crate) fn publish_airbend_arrival(state: &mut State, arrival: &ZoneArrival) -> Result<(), EventError> { f::publish_airbend_arrival(&H, state, arrival) }
pub(crate) fn publish_attacking_opponent_top(state: &mut State, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<FaceUpExileProof, EventError> { f::publish_attacking_opponent_top(&H, state, actor, owner, arrivals, cause) }
pub(crate) fn is_controller_end_step(state: &State, controller: SeatId, occurrence: EventId) -> bool { f::is_controller_end_step(&H, state, controller, occurrence) }
pub(crate) fn publish_end_step_opponent_top(state: &mut State, actor: SeatId, owner: SeatId, arrival: &ZoneArrival, end_step: EventId) -> Result<FaceUpExileProof, EventError> { f::publish_end_step_opponent_top(&H, state, actor, owner, arrival, end_step) }
pub fn face_up_exile_proof_matches(state: &State, event: EventId, actor: SeatId, object: ObjectRef, price: PermittedPlayPrice, issued_own_turn: u64) -> bool { f::face_up_exile_proof_matches(&H, state, event, actor, object, price, issued_own_turn) }
pub fn face_up_exile_proof_matches_timing(state: &State, event: EventId, actor: SeatId, object: ObjectRef, price: PermittedPlayPrice, issued_own_turn: u64, duration: PlayPermissionDuration, issued_turn: Option<u64>) -> bool { f::face_up_exile_proof_matches_timing(&H, state, event, actor, object, price, issued_own_turn, duration, issued_turn) }
