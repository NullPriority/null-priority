#![forbid(unsafe_code)]
//! Authoritative scheduler core: decision issuance, reply validation,
//! priority policies, yield lifetimes, stabilization, stack placement,
//! execution loop, and restored continuation validation.
//!
//! Extracted from `np-rules-native` (`rules-runtime/src/game/scheduler.rs` and
//! `scheduler/{placement,execution,continuation,policies,yield_lifetime,choices,
//! stabilization,replies,rule_modes,locked_allocation,retarget_groups,types,
//! dungeon_disclosure}.rs`). Calls into unextracted runtime modules (`actions`,
//! `attachments`, `combat`, `effects`, `events`, `layers`, `sba`, non-trivial
//! `state` mutations, and sibling `scheduler` flow modules) are routed through
//! [`host::SchedulerCoreHost`].

pub use np_rule_kernel::priority;

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub mod scheduler;

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{actions, artifacts, attachments, combat, effects, layers, rules_profile, sba, state, wire};

#[cfg(feature = "native-game")]
pub(crate) mod events {
    pub use np_card_program::event_spec::Timing;
    pub use np_rules_state_data::events::departures::{DepartureReceipt, DepartureRow};
    pub use np_rules_state_data::events::*;

    use crate::state::{ObjectRef, State};

    #[inline]
    pub fn journal(state: &State) -> &[Event] {
        &state.events.journal
    }

    #[inline]
    pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
        let events = journal(state);
        &events[events.partition_point(|event| event.id <= cursor)..]
    }

    #[inline]
    pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
        let events = journal(state);
        let idx = events.binary_search_by_key(&id, |event| event.id).ok()?;
        events.get(idx)
    }

    #[inline]
    pub fn tail(state: &State) -> EventId {
        state.events.journal.last().map_or(EventId(0), |event| event.id)
    }

    #[inline]
    pub fn last_event_id(state: &State) -> Option<EventId> {
        state.events.journal.last().map(|event| event.id)
    }

    #[inline]
    pub fn departure(state: &State, reference: ObjectRef) -> Option<&DepartureReceipt> {
        state.events.departures.0.iter().rev().find_map(|row| match row {
            DepartureRow::Committed(receipt) if receipt.before.object == reference => {
                Some(receipt)
            }
            _ => None,
        })
    }

    #[inline]
    pub fn event_time(state: &State, id: EventId) -> Option<event_time_index::TimeKey> {
        let index = state.events.event_time.as_ref()?;
        let pos = index.segments.partition_point(|seg| seg.first <= id);
        pos.checked_sub(1).map(|i| index.segments[i].time)
    }

    #[inline]
    pub fn has_event_time(state: &State, id: EventId) -> bool {
        event_time(state, id).is_some()
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod profile {
    #[inline]
    pub fn scope<T>(_name: &'static str, f: impl FnOnce() -> T) -> T {
        f()
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::{
        actions, artifacts, attachments, combat, effects, events, layers, profile, rules_profile,
        sba, scheduler, state, wire,
    };
    pub(crate) mod ext_prelude {
        pub(crate) use crate::data_ext::{
            CardDefinitionExt, CardExt, CardObjectsExt, CharacteristicFactsExt, CombatStateExt,
            CostDeclarationExt, DamageContinuationExt, EventKindExt, GameConfigExt,
            PaidCostReceiptExt, PlayerExt, SbaChoiceExt, StateExt, StateManaExt, StateObjectsExt,
            StatePlayPermissionsExt, StateTransactionExt, TriggerContextExt, ZoneDetailsZoneExt,
        };
        pub(crate) use crate::scheduler::rule_modes::{
            IdenticalTriggerOrderExt, MulliganBottomTimingExt, PriorityFenceModeExt,
            SchedulerRuleModesExt,
        };
        pub(crate) use crate::scheduler::types::{PendingKindExt, SchedulerStateExt};
        pub(crate) use crate::scheduler::NativeDecisionReceiptExt;
    }
}
