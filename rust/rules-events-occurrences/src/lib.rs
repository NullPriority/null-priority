#![forbid(unsafe_code)]
//! Extracted authoritative event occurrence matching, discovery, and validation
//! (`np-rules-events-occurrences`).
//!
//! Calls into unextracted runtime modules (`layers`, `combat`, `actions`, `attachments`,
//! `effects`, `scheduler`, and sibling `events/*` modules) flow through
//! [`host::EventOccurrencesHost`].

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub mod events {
    pub use np_rules_state_data::events::counters::CounterPaymentCause;
    pub use np_rules_state_data::events::damage::*;
    pub use np_rules_state_data::events::departures::*;
    pub use np_rules_state_data::events::event_time_index::{EventTimeIndex, EventTimePhase, TimeKey};
    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct EventTimeStamp {
        pub revision: u64,
        pub turn_sequence: u64,
        pub active_player: Option<crate::state::SeatId>,
        pub phase: EventTimePhase,
        pub step: crate::scheduler::Step,
        pub step_occurrence: u64,
    }
    impl EventTimeStamp {
        pub fn capture(state: &State) -> Self {
            let t = &state.scheduler.turn;
            Self { revision: state.revision(), turn_sequence: state.turn_sequence(), active_player: (t.number != 0).then_some(t.active), phase: EventTimePhase::for_step(t.step), step: t.step, step_occurrence: state.scheduler.step_occurrence }
        }
    }
    pub use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
    pub use np_rules_state_data::events::library_results::LibraryActionKind;
    pub use np_rules_state_data::events::occurrences::{TargetedPermanent, TriggerContext, TriggerReceiptId};
    pub use np_rules_state_data::events::subscriptions::{
        BoundMember, DrawFacts, DrawHistory, EntryPaidMethod, PaidEntryCopyReceipt, TriggerUsage,
        ZoneDetails,
    };
    pub use crate::host::{ObservationWindow, Observer, SubscriptionContext, ZoneMember};
    pub use np_rules_state_data::events::triggers::{Trigger, TriggerId, TriggerOrder, TriggerSpec, TriggerState};
    pub use np_rules_state_data::events::turn_occurrences::{TokenTurnMark, TurnOccurrences};
    pub use np_rules_state_data::events::zone::{ZoneArrival, ZoneDeparture};
    pub use np_rules_state_data::events::{
        ActivationAttachmentSnapshot, Event, EventError, EventId, EventKind, EventState,
        OfferingPayment,
    };
    pub use np_rules_state_data::effects::DelayClock;
    pub use np_card_program::event_spec::subscriptions::*;

    #[path = "../occurrences.rs"]
    pub mod occurrences;
    #[path = "../turn_occurrences.rs"]
    pub mod turn_occurrences;

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub enum DrawMode { Opening, DuringPlay }

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct CommittedLibraryAction {
        pub actor: crate::state::SeatId,
        pub library_owner: crate::state::SeatId,
        pub kind: LibraryActionKind,
        pub cause: Option<EventId>,
    }

    use crate::data_ext::EventTimeIndexExt;
    use crate::state::{ObjectRef, State};

    pub use self::history::{event_at, event_at_rows, event_cause_at, event_kind_at, next_event_id, reserve_event_ids};

    pub mod history {
        use super::{Event, EventError, EventId, EventKind, journal, tail};
        use crate::state::State;
        #[inline] pub fn event_at(state: &State, id: EventId) -> Option<&Event> { event_at_rows(journal(state), id) }
        #[inline]
        pub fn event_at_rows(rows: &[Event], id: EventId) -> Option<&Event> {
            let first = rows.first()?.id;
            if first.0 == 0 { return None; }
            let event = rows.get(usize::try_from(id.0.checked_sub(first.0)?).ok()?)?;
            (event.id == id).then_some(event)
        }
        #[inline] pub fn event_kind_at(state: &State, id: EventId) -> Option<&EventKind> { event_at(state, id).map(|e| &e.kind) }
        #[inline] pub fn event_cause_at(state: &State, id: EventId) -> Option<EventId> { event_at(state, id)?.cause }
        #[inline]
        pub fn reserve_event_ids(state: &State, count: usize, exhausted: &'static str) -> Result<(), EventError> {
            tail(state).0.checked_add(u64::try_from(count).map_err(|_| EventError::Invalid(exhausted))?)
                .ok_or(EventError::Invalid(exhausted))?;
            Ok(())
        }
        #[inline]
        pub fn next_event_id(state: &State, exhausted: &'static str) -> Result<EventId, EventError> {
            tail(state).0.checked_add(1).map(EventId).ok_or(EventError::Invalid(exhausted))
        }
    }

    pub mod subscriptions {
        pub use np_card_program::event_spec::subscriptions::*;
        pub use np_rules_state_data::events::subscriptions::*;
        pub use crate::host::{ObservationWindow, Observer, SubscriptionContext, ZoneMember};
        pub use crate::data_ext::LibraryTimingExt as LibraryTimingRuntime;
        pub trait InterveningConditionRuntime {
            fn holds(&self, host: &dyn crate::host::EventOccurrencesHost, state: &crate::state::State, catalog: &crate::artifacts::Catalog, context: crate::host::MatchContext) -> Result<bool, super::EventError>;
        }
        impl InterveningConditionRuntime for np_card_program::event_spec::InterveningCondition {
            fn holds(&self, host: &dyn crate::host::EventOccurrencesHost, state: &crate::state::State, catalog: &crate::artifacts::Catalog, context: crate::host::MatchContext) -> Result<bool, super::EventError> {
                host.intervening_condition_holds_in_state(self, state, catalog, context)
            }
        }
    }

    pub mod death_observers {
        pub use np_card_program::event_spec::death_observers::*;
    }
    pub mod departures {
        pub use np_rules_state_data::events::departures::*;
        use crate::data_ext::DepartureHistoryExt;
        #[inline]
        pub fn departure(state: &crate::state::State, reference: crate::state::ObjectRef) -> Option<&DepartureReceipt> {
            state.events.departures.get(reference)
        }
    }
    pub use self::departures::departure;
    pub mod triggers {
        pub use np_rules_state_data::events::triggers::*;
        #[inline]
        pub fn has_waiting_triggers(state: &crate::state::State) -> bool {
            state.events.triggers.pending.iter().any(|b| !b.triggers.is_empty())
        }
    }

    #[inline] pub fn journal(state: &State) -> &[Event] { &state.events.journal }
    #[inline] pub fn tail(state: &State) -> EventId { state.events.journal.last().map(|e| e.id).unwrap_or(state.events.prefix_through) }
    #[inline] pub fn events_after(state: &State, cursor: EventId) -> &[Event] { let e = journal(state); &e[e.partition_point(|ev| ev.id <= cursor)..] }
    #[inline] pub fn has_event_time(state: &State) -> bool { state.events.event_time.is_some() }
    #[inline] pub fn event_time(state: &State, event: EventId) -> Option<EventTimeStamp> { event_at(state, event)?; state.events.event_time.as_ref()?.time(event) }
    pub fn emit(state: &mut State, kind: EventKind) -> Result<EventId, EventError> { append_event(state, None, kind) }
    pub fn emit_caused(state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, EventError> { append_event(state, Some(cause), kind) }
    fn append_event(state: &mut State, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        let id = EventId(tail(state).0.checked_add(1).ok_or(EventError::Invalid("event ID overflow"))?);
        let ts = state.events.event_time.is_some().then(|| EventTimeStamp::capture(state));
        if let (Some(index), Some(ts)) = (state.events.event_time.as_mut(), ts) {
            index.append(id, ts)?;
        }
        state.events.journal.push(Event { id, cause, kind });
        Ok(id)
    }
    #[inline]
    pub fn damage_dealer_attachment_observed(state: &State, event: EventId, creature: ObjectRef, provider: ObjectRef) -> bool {
        events_after(state, event).iter().any(|r| matches!(&r.kind, EventKind::EventObjectAttachmentObservers { creature: h, providers } if r.cause == Some(event) && *h == creature && providers.contains(&provider)))
    }
}

#[cfg(feature = "native-game")] pub use events::{occurrences, turn_occurrences};
#[cfg(feature = "native-game")] pub use host::EventOccurrencesHost;

#[cfg(feature = "native-game")]
#[allow(unreachable_pub)]
pub(crate) mod artifacts {
    pub use crate::data_ext::CardDefinitionOccExt as CardDefinitionExt;
    pub use crate::host::LiveAbilityPrograms;
    pub use np_game_catalog::artifacts::Catalog;
    pub use np_rules_state_data::artifacts::*;
}

#[cfg(feature = "native-game")]
#[allow(unreachable_pub)]
pub(crate) mod actions {
    pub use np_rules_state_data::actions::*;
    #[derive(Clone, Debug, Eq, PartialEq)]
    pub struct PreparedWard {
        pub source: crate::state::ObjectRef,
        pub controller: crate::state::SeatId,
        pub card: String,
        pub cost: WardPaymentCost,
    }
}
#[cfg(feature = "native-game")]
pub use actions::PreparedWard;
#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{effects, sba, state, wire};
#[cfg(feature = "native-game")]
#[allow(unreachable_pub)]
pub(crate) mod attachments {
    pub use crate::host::AttachmentLink;
    pub use np_rules_state_data::attachments::*;
}
#[cfg(feature = "native-game")]
#[allow(unreachable_pub)]
pub(crate) mod combat {
    pub use crate::host::CombatError;
    pub use np_rules_state_data::combat::*;
}

#[cfg(feature = "native-game")]
#[allow(unreachable_pub)]
pub(crate) mod scheduler {
    pub use np_rules_state_data::scheduler::*;
    use crate::state::{SeatId, State};
    #[inline] pub fn turn(state: &State) -> &TurnState { &state.scheduler.turn }
    #[inline] pub fn active_player(state: &State) -> SeatId { state.scheduler.turn.active }
    #[inline] pub fn stack(state: &State) -> &[StackEntry] { &state.scheduler.stack }
    #[inline]
    pub fn pending_trigger_frames(state: &State) -> impl Iterator<Item = &crate::events::Trigger> {
        let (first, remaining) = match state.scheduler.pending.as_ref().map(|p| &p.kind) {
            Some(np_rules_state_data::scheduler::types::PendingKind::TriggerTarget { trigger, remaining, .. }) => (Some(trigger.as_ref()), remaining.as_slice()),
            Some(np_rules_state_data::scheduler::types::PendingKind::TriggerOrder { request, .. }) => (None, request.triggers.as_slice()),
            _ => (None, &[][..]),
        };
        first.into_iter().chain(remaining)
    }
}

#[cfg(feature = "native-game")]
#[allow(unreachable_pub)]
pub(crate) mod layers {
    pub use crate::host::{ActiveAbilities, CharacteristicRead, MatchContext, PhaseStatusUpdate};
    pub use np_rules_state_data::layers::*;
}

#[cfg(feature = "native-game")]
#[allow(unreachable_pub)]
pub(crate) mod profile {
    #[inline] pub fn scope<T>(_name: &'static str, f: impl FnOnce() -> T) -> T { f() }
}

#[cfg(feature = "native-game")]
#[allow(unreachable_pub, unused_imports)]
pub(crate) mod game {
    pub(crate) use crate::{actions, artifacts, attachments, combat, effects, events, layers, profile, sba, scheduler, state, wire};
    pub(crate) mod ext_prelude {
        pub(crate) use crate::data_ext::*;
        pub(crate) use crate::events::occurrences::TriggerContextExt;
        pub(crate) use crate::events::turn_occurrences::TurnOccurrencesExt;
    }
}
