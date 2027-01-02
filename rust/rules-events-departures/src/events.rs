//! Internal `events` module facade matching `rules-runtime/src/game/events.rs`
//! so extracted `super::` imports resolve verbatim.

pub mod death_observers;
pub mod departures;
pub mod destruction_regeneration;
pub mod library_disclosure;
pub mod library_results;

pub use self::departures::{
    DepartureHistoryExt, DepartureReceiptExt, DepartureRowExt, PrivateZoneLinkExt,
    ZoneDepartureDeparturesExt, capture_elimination_departures, is_current_turn_discard_arrival,
    publish_elimination_departures,
};
pub use self::departures::{
    CapturedDeparture, DepartureCause, DepartureDemand, DepartureHistory, DepartureReceipt,
    PaidDepartureKind, QuantityDemand, departure, paid_departure, paid_selected_departure,
};
pub use self::destruction_regeneration::{
    DestructionCauseExt, DestructionContinuationExt, RegenerationStateExt,
    validate_regeneration_targets,
};
pub use self::destruction_regeneration::{
    DeathExileMark, DestructionCause, DestructionChoice, DestructionContinuation, DestructionDraft,
    DestructionOption, DestructionOutcome, DestructionProgress, DestructionProposal,
    DestructionReplacement, DestructionSelection, commit_destructions, expire_death_exile_marks,
    expire_regeneration_shields, grant_controlled_regeneration_shields, grant_regeneration_shield,
    grant_source_regeneration_shield, has_death_exile_mark, mark_death_exile,
    prepare_destruction_progress, prepare_destructions, prune_death_exile_marks,
    resume_destruction, validate_destruction_continuation,
};
pub use self::library_disclosure::{
    LibraryRevealReceiptExt, discard_receipt, is_controller_end_step,
    own_graveyard_play_declaration, publish_airbend_arrival, publish_attacking_opponent_top,
    publish_combat_impulse_exile, publish_end_step_opponent_top, publish_hand_disclosure,
    publish_opponent_top_for_turn, publish_opponent_top_prefix_until_next_own_turn,
    publish_own_graveyard_permanent_play, reveal_public_library_top_caused,
    shuffle_library_below_selection, validate_held_public_library_reveal_caused,
};
pub use self::library_disclosure::{
    ExileFace, FaceUpExileProof, LibraryRevealReceipt, face_up_exile_proof_matches,
    face_up_exile_proof_matches_timing, public_library_top_matches, publish_effect_discard,
    publish_face_up_exile, publish_face_up_exile_with_duration, publish_selected_library_reveal,
    reveal_public_library_top, shuffle_library_for_effect, validate_held_public_library_reveal,
    validate_owner_library_shuffle,
};
pub use self::library_results::{LibraryActionKindExt, explorer_facts};
pub use self::library_results::{
    CommittedLibraryAction, EntryRequirement, LibraryActionKind, move_zone_search_result,
    publish_library_result,
};

pub use crate::data_ext::{CounterAmountUpdate, EventStateExt, EventTimeStamp, Observer};
pub use crate::host::{Candidate, ReplacementClass, ReplacementOffer, ZoneDraftHandle};
pub use np_card_program::event_spec::subscriptions::{
    EntryComparison, SubjectRelation, Subscription, ZoneTiming,
};
pub use np_card_program::event_spec::{
    AttackSubject, Cardinality, InterveningCondition, SourceRoster, Timing,
};
pub use np_rules_state_data::events::event_context::ZoneChangeParticipants;
pub use np_rules_state_data::events::occurrences::TriggerContext;
pub use np_rules_state_data::events::subscriptions::EntryPaidMethod;
pub use np_rules_state_data::events::tap::CommittedTapCause;
pub use np_rules_state_data::events::triggers::{Trigger, TriggerId};
pub use np_rules_state_data::events::*;

use crate::data_ext::{EventTimeIndexExt, capture_event_time};
use np_rules_state_data::state::State;

#[inline]
pub fn journal(state: &State) -> &[Event] {
    &state.events.journal
}

#[inline]
pub fn tail(state: &State) -> EventId {
    state.events.last_event()
}

#[inline]
pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
    let rows = journal(state);
    &rows[rows.partition_point(|e| e.id <= cursor)..]
}

#[inline]
pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
    history::event_at_rows(journal(state), id)
}

#[inline]
pub fn has_event_time(state: &State) -> bool {
    state.events.event_time.is_some()
}

#[inline]
pub fn event_time(state: &State, event: EventId) -> Option<EventTimeStamp> {
    event_at(state, event)?;
    state.events.event_time.as_ref()?.time(event)
}

#[inline]
pub fn emit(state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
    let time = state
        .events
        .event_time
        .as_ref()
        .map(|_| capture_event_time(state));
    state.events.append_at(None, kind, time)
}

#[inline]
pub fn emit_caused(
    state: &mut State,
    cause: EventId,
    kind: EventKind,
) -> Result<EventId, EventError> {
    let time = state
        .events
        .event_time
        .as_ref()
        .map(|_| capture_event_time(state));
    state.events.append_at(Some(cause), kind, time)
}

pub(crate) mod history {
    use super::*;

    #[inline]
    pub fn event_at_rows(rows: &[Event], id: EventId) -> Option<&Event> {
        rows.binary_search_by_key(&id, |e| e.id)
            .ok()
            .map(|idx| &rows[idx])
    }

    #[inline]
    pub(crate) fn reserve_event_ids(
        state: &State,
        count: usize,
        exhausted: &'static str,
    ) -> Result<(), EventError> {
        let span = u64::try_from(count).map_err(|_| EventError::Invalid(exhausted))?;
        tail(state)
            .0
            .checked_add(span)
            .ok_or(EventError::Invalid(exhausted))?;
        Ok(())
    }
}

pub(crate) mod replacement_order {
    use super::{EventError, EventId};
    pub use crate::host::{Candidate, ReplacementClass, ReplacementOffer};
    pub use np_rules_state_data::events::replacement_order::{
        Application, EventPath, IntrinsicRule, ReplacementChoice, RuleOccurrence, Selection,
    };

    #[inline]
    pub(crate) fn require_nonzero_event(
        event: EventId,
        message: &'static str,
    ) -> Result<(), EventError> {
        if event.0 == 0 {
            return Err(EventError::Invalid(message));
        }
        Ok(())
    }
}

pub(crate) mod subscriptions {
    pub use crate::data_ext::Observer;
    pub use np_card_program::event_spec::subscriptions::{
        EntryComparison, SubjectRelation, Subscription, ZoneTiming,
    };
    pub use np_card_program::event_spec::{
        AttackSubject, Cardinality, InterveningCondition, SourceRoster, Timing,
    };
    pub use np_rules_state_data::events::subscriptions::*;
}

pub(crate) mod tap {
    pub use crate::host::TapPlan;
    pub use np_rules_state_data::events::tap::CommittedTapCause;
}
