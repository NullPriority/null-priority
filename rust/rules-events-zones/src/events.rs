//! Internal `events` module facade matching `rules-runtime/src/game/events.rs`
//! so extracted `super::` imports resolve verbatim.

pub mod entry_observers;
pub mod entry_precommit;
pub mod token_observers;
pub mod zone;

pub use self::entry_precommit::{EntryPlanExt, PaidEntryHasteExt};
pub use self::zone::{
    DepartureRequests, EventKindExt, ZoneBasisExt, ZoneChoiceKindExt, ZoneContinuationExt,
    ZoneDepartureZoneExt, ZoneDetailsZoneExt, ZoneOptionsExt, ZoneProposalExt,
    prepare_zone_with_options, publish_distributed_token_entries,
};
pub use self::zone::{ZoneDraft, ZoneProgress};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryRequirement {
    Normal,
    Tapped,
}

pub use crate::data_ext::{
    CounterAmountUpdate, DepartureDemand, EventStateExt, EventTimeStamp, Observer,
};
pub use np_rules_state_data::events::departures::{DepartureCause, PaidDepartureKind};
pub use crate::host::{Candidate, ReplacementClass, ReplacementOffer};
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
pub(crate) fn departure_receipt(
    state: &State,
    subject: np_rules_state_data::state::ObjectRef,
) -> Option<&np_rules_state_data::events::departures::DepartureReceipt> {
    use np_rules_state_data::events::departures::DepartureRow;
    let idx = state
        .events
        .departures
        .0
        .binary_search_by_key(&subject, |row| match row {
            DepartureRow::Committed(receipt) => receipt.before.object,
            DepartureRow::Legacy(legacy) => legacy.subject,
        })
        .ok()?;
    match state.events.departures.0.get(idx)? {
        DepartureRow::Committed(receipt) => Some(receipt),
        DepartureRow::Legacy(_) => None,
    }
}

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
pub fn counter_name(kind: np_card_program::artifacts::CounterKind) -> &'static str {
    kind.name()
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
    pub(crate) fn event_kind_at(state: &State, id: EventId) -> Option<&EventKind> {
        event_at(state, id).map(|e| &e.kind)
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

pub(crate) mod chosen_type {
    use super::{AttackSubject, Timing};
    use crate::game::ext_prelude::CardDefinitionExt as _;
    use np_rules_state_data::artifacts::entry::ExternalEntryCounterAmount;
    use np_rules_state_data::artifacts::{
        AbilityKind, CardDefinition, EntryRule, LibraryInstruction, Operation,
        VariableSelectionPolicy,
    };

    pub(crate) fn requires_receipt(definition: &CardDefinition) -> bool {
        if definition.all_face_abilities().any(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::Entry {
                    rule: EntryRule::ExternalEntryCounters {
                        amount_source: ExternalEntryCounterAmount::SourceChosenCreatureType,
                        ..
                    },
                }
            ) || matches!(
                ability.instructions.as_slice(),
                [Operation::Library {
                    instruction: LibraryInstruction::VariableSelection {
                        selection_policy:
                            VariableSelectionPolicy::UpToSourceChosenCreatureType { .. },
                        ..
                    }
                }]
            )
        }) {
            return true;
        }
        definition
            .all_face_abilities()
            .filter_map(|ability| match &ability.kind {
                AbilityKind::Triggered { event } => Some(event),
                _ => None,
            })
            .flat_map(|event| event.subscriptions().iter())
            .any(|sub| {
                matches!(
                    sub.timing,
                    Timing::ChosenTypeEntry { .. }
                        | Timing::Attack {
                            subject: AttackSubject::ControlledChosenType
                        }
                )
            })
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
    pub use np_rules_state_data::events::tap::{CommittedTapCause, SelectedTapPayment};
}
