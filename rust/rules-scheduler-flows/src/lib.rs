#![forbid(unsafe_code)]
//! Extracted scheduler flow modules (`np-rules-scheduler-flows`).
//!
//! Covers: `cascade`, `child_cast`, `copied_choices`, `departed_turns`, `entry`,
//! `mana_retention`, `miracle`, `opening`, `opening_hand_redraw`, `phase_insertion`,
//! `runestone`, `siege`, `stack_exile`, `suspend`, `top_library_cast`, `turn`,
//! and `turn_agenda`.
//!
//! Calls into unextracted `np-rules-native` runtime subsystems are routed through
//! [`SchedulerFlowsHost`].

#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub use host::{
    ActiveAbilities, ChildProposal, PaymentQuote, QuoteDomainUpdate, QuotedSlotDomain,
    ReplyCompleteness, SchedulerFlowsHost, TargetContext, Work,
};

#[cfg(feature = "native-game")]
pub use np_rules_state_data::scheduler::rule_modes::MulliganBottomTiming;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::scheduler::types::{
    AfterChecks, DecisionRole, Direction, LibraryPileReply, PendingDecision, PendingKind,
    ProgramRef, PublicStackAnnouncement, SchedulerEvent, SchedulerState, StackConclusion,
    StackDisclosureBasis, StackEntry, StackKind, StackObject, Step, TurnState,
};
#[cfg(feature = "native-game")]
pub use np_rules_state_data::scheduler::NativeDecisionReceipt;

#[cfg(feature = "native-game")]
pub(crate) mod data_ext;

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{
    actions, artifacts, attachments, combat, effects, layers, rules_profile, sba, state, wire,
};

#[cfg(feature = "native-game")]
pub(crate) mod events {
    pub use crate::host::OpeningDrawReason;
    pub use np_rules_state_data::events::departures::DepartureReceipt;
    pub use np_rules_state_data::events::event_time_index::EventTimePhase;
    pub use np_rules_state_data::events::*;

    use crate::Step;
    use crate::state::{ObjectRef, SeatId, State};
    use serde::{Deserialize, Serialize};

    #[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
    #[serde(deny_unknown_fields)]
    pub struct EventTimeStamp {
        pub revision: u64,
        pub turn_sequence: u64,
        pub active_player: Option<SeatId>,
        pub phase: EventTimePhase,
        pub step: Step,
        pub step_occurrence: u64,
    }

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
    pub fn event_time(state: &State, event: EventId) -> Option<EventTimeStamp> {
        event_at(state, event)?;
        let index = state.events.event_time.as_ref()?;
        let pos = index.segments.partition_point(|seg| seg.first <= event);
        let key = index.segments.get(pos.checked_sub(1)?)?.time;
        Some(EventTimeStamp {
            revision: key.revision,
            turn_sequence: key.turn_sequence,
            active_player: key.active_player,
            phase: EventTimePhase::for_step(key.step),
            step: key.step,
            step_occurrence: key.step_occurrence,
        })
    }

    #[inline]
    pub fn has_event_time(state: &State) -> bool {
        state.events.event_time.is_some()
    }

    #[inline]
    pub fn tail(state: &State) -> EventId {
        state.events.journal.last().map_or(EventId(0), |e| e.id)
    }

    #[inline]
    pub fn departure(state: &State, reference: ObjectRef) -> Option<&DepartureReceipt> {
        use np_rules_state_data::events::departures::DepartureRow;
        state.events.departures.0.iter().rev().find_map(|row| match row {
            DepartureRow::Committed(receipt) if receipt.before.object == reference => {
                Some(receipt)
            }
            _ => None,
        })
    }
}

#[cfg(feature = "native-game")]
pub(crate) const EFFECT_CHOICE_OFFER: wire::OfferId = wire::OfferId(0);

#[cfg(feature = "native-game")]
pub(crate) fn live(state: &state::State, seat: state::SeatId) -> bool {
    state.player(seat).is_ok_and(|player| player.in_game)
}

#[cfg(feature = "native-game")]
pub fn stack(state: &state::State) -> &[StackEntry] {
    &state.scheduler.stack
}

#[cfg(feature = "native-game")]
pub(crate) fn invalid_state(error: impl std::fmt::Display) -> wire::Error {
    wire::Error::new(wire::ErrorCode::InvalidState, error.to_string())
}

#[cfg(feature = "native-game")]
pub(crate) fn increment(counter: u64, label: &str) -> Result<u64, wire::Error> {
    counter.checked_add(1).ok_or_else(|| invalid_state(label))
}

#[cfg(feature = "native-game")]
pub(crate) fn validate_pending_header(
    state: &state::State,
    pending: &PendingDecision,
) -> Result<(), wire::Error> {
    if pending.id.0 == 0
        || pending.id.0 != state.scheduler.next_decision
        || !live(state, pending.actor)
    {
        return Err(invalid_state("Invalid saved decision identity"));
    }
    let issued_revision = pending
        .issued_revision
        .or_else(|| pending.id.0.checked_sub(1));
    if issued_revision != Some(state.revision()) {
        return Err(invalid_state(
            "Pending decision belongs to another revision",
        ));
    }
    Ok(())
}

/// Pure selection-decoding helpers mirrored from `rules-runtime/src/game/scheduler/choices.rs`.
#[cfg(feature = "native-game")]
pub(crate) mod choices {
    use crate::events::ZoneSelection;
    use crate::wire::{ChoiceValue, Error, ErrorCode, Selection};

    pub(crate) const ZONE_REPLACEMENT_SLOT: &str = "replacement";

    fn selection_error(message: &str) -> Error {
        Error::new(ErrorCode::InvalidSelection, message)
    }

    pub(crate) fn exact_slot_values<'a>(
        selection: &'a Selection,
        slot: &str,
    ) -> Result<&'a [ChoiceValue], Error> {
        let mut matches = selection.choices.iter().filter(|choice| choice.slot == slot);
        let found = matches
            .next()
            .ok_or_else(|| selection_error("Missing required choice"))?;
        if matches.next().is_some() {
            return Err(selection_error("Duplicate choice slot"));
        }
        Ok(&found.values)
    }

    pub(crate) fn exact_single_value<'a>(
        selection: &'a Selection,
        slot: &str,
    ) -> Result<&'a ChoiceValue, Error> {
        match exact_slot_values(selection, slot)? {
            [value] => Ok(value),
            _ => Err(selection_error("Expected exactly one choice")),
        }
    }

    pub(crate) fn exact_option_id<'a>(
        selection: &'a Selection,
        slot: &str,
    ) -> Result<&'a str, Error> {
        match exact_single_value(selection, slot)? {
            ChoiceValue::Option { id } => Ok(id.as_str()),
            _ => Err(selection_error("Expected exactly one option choice")),
        }
    }

    pub(crate) fn decode_zone_replacement(selection: &Selection) -> Result<ZoneSelection, Error> {
        match exact_option_id(selection, ZONE_REPLACEMENT_SLOT)? {
            "command" => Ok(ZoneSelection::Command),
            "normal" => Ok(ZoneSelection::Normal),
            _ => Err(selection_error("Replacement is no longer offered")),
        }
    }

    pub(crate) fn zone_replacement_slot() -> crate::wire::ChoiceSlot {
        crate::wire::ChoiceSlot {
            id: ZONE_REPLACEMENT_SLOT.into(),
            min: 1,
            max: 1,
            options: vec![
                ChoiceValue::Option { id: "normal".into() },
                ChoiceValue::Option { id: "command".into() },
            ],
        }
    }
}

#[cfg(feature = "native-game")]
pub mod cascade;
#[cfg(feature = "native-game")]
pub mod child_cast;
#[cfg(feature = "native-game")]
pub mod copied_choices;
#[cfg(feature = "native-game")]
pub mod departed_turns;
#[cfg(feature = "native-game")]
pub mod entry;
#[cfg(feature = "native-game")]
pub mod mana_retention;
#[cfg(feature = "native-game")]
pub mod miracle;
#[cfg(feature = "native-game")]
pub mod opening;
#[cfg(feature = "native-game")]
pub mod opening_hand_redraw;
#[cfg(feature = "native-game")]
pub mod phase_insertion;
#[cfg(feature = "native-game")]
pub mod runestone;
#[cfg(feature = "native-game")]
pub mod siege;
#[cfg(feature = "native-game")]
pub mod stack_exile;
#[cfg(feature = "native-game")]
pub mod suspend;
#[cfg(feature = "native-game")]
pub mod top_library_cast;
#[cfg(feature = "native-game")]
pub mod turn;
#[cfg(feature = "native-game")]
pub mod turn_agenda;

#[cfg(feature = "native-game")]
pub use self::departed_turns::{
    DepartedTurnBoundary, TurnDeparture, has_departed_turn_visit_after,
};
#[cfg(feature = "native-game")]
pub use self::opening::{
    MulliganStatus, OpeningDecisionKind, OpeningDecisionScope, OpeningHandAction,
    OpeningHandActionKind, OpeningHandReply, mulligan_penalty, mulligan_round, mulligan_status,
    opening_decision_scope,
};
#[cfg(feature = "native-game")]
pub use self::phase_insertion::{ExtraCombatScheduleKind, PhaseBoundary};
#[cfg(feature = "native-game")]
pub use self::turn::{
    active_player, apnap_order, apply_optional_untap_plan, classify_skip_resume,
    current_turn_entry, extra_turns, last_normal_turn_player, phase_index, resolve_step_skip,
    scheduled_turn_skips, step_occurrence, turn, turn_reversal_count, turn_start_skip_required,
    upkeep_completed, validate_optional_untap_sources,
};
#[cfg(feature = "native-game")]
pub use self::turn_agenda::{
    BoundarySkipEntry, BoundarySkipQueue, DelayedCleanupKind, OptionalUntapPlan,
    OptionalUntapSource, ScheduledEndCleanupQueue, SkippableBoundary, TurnEntry, TurnEntryId,
    TurnGrantSource, TurnSkipResumeKind,
};
#[cfg(feature = "native-game")]
pub use self::child_cast::{ChildManaExt, ChildQuoteExt, ChildSelectionsExt};
#[cfg(feature = "native-game")]
pub use self::copied_choices::ChoicesExt;
#[cfg(feature = "native-game")]
pub use self::entry::EntryFrameExt;
#[cfg(feature = "native-game")]
pub use self::mana_retention::ResumeExt;
#[cfg(feature = "native-game")]
pub use self::miracle::{RevealExt, RevealExt2, TurnRevealExt};
#[cfg(feature = "native-game")]
pub use self::opening::BottomCohortExt;
#[cfg(feature = "native-game")]
pub use self::phase_insertion::{
    BeginningInsertionsExt, ExtraCombatAgendaExt, InsertedPhaseKindExt,
};
#[cfg(feature = "native-game")]
pub use self::turn_agenda::{
    BoundarySkipEntryExt, BoundarySkipQueueExt, DelayedCleanupKindTurnAgendaExt,
    ScheduledEndCleanupQueueExt, TurnAgendaExt, TurnEntryExt,
};

/// Mirror of `rules-runtime/src/game/` namespace so extracted modules stay minimal-diff.
#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::{
        actions, artifacts, attachments, combat, effects, events, layers, rules_profile, sba,
        state, wire,
    };
    pub(crate) mod scheduler {
        pub(crate) use crate::{
            EFFECT_CHOICE_OFFER, MulliganBottomTiming, NativeDecisionReceipt, PendingDecision,
            PendingKind, ProgramRef, SchedulerEvent, StackDisclosureBasis, StackEntry, StackKind,
            StackObject, Step, TurnEntryId, TurnGrantSource, TurnState, apnap_order, cascade,
            child_cast, choices, copied_choices, departed_turns, entry, invalid_state, live,
            mana_retention, miracle, opening, opening_hand_redraw, phase_insertion, runestone,
            siege, stack, stack_exile, suspend, top_library_cast, turn, turn_agenda,
        };
    }
    pub(crate) mod ext_prelude {
        pub(crate) use crate::child_cast::{ChildManaExt, ChildQuoteExt, ChildSelectionsExt};
        pub(crate) use crate::copied_choices::ChoicesExt;
        pub(crate) use crate::data_ext::{
            CharacteristicFactsTypeExt, CostDeclarationModesExt, GameConfigExt,
            NativeDecisionReceiptExt, SchedulerRuleModesExt, StateFlowAccessExt,
            ZoneContinuationExt, ZoneProposalExt,
        };
        pub(crate) use crate::entry::EntryFrameExt;
        pub(crate) use crate::mana_retention::ResumeExt;
        pub(crate) use crate::miracle::{RevealExt, RevealExt2, TurnRevealExt};
        pub(crate) use crate::opening::BottomCohortExt;
        pub(crate) use crate::phase_insertion::{
            BeginningInsertionsExt, ExtraCombatAgendaExt, InsertedPhaseKindExt,
        };
        pub(crate) use crate::turn_agenda::{
            BoundarySkipEntryExt, BoundarySkipQueueExt, DelayedCleanupKindTurnAgendaExt,
            ScheduledEndCleanupQueueExt, TurnAgendaExt, TurnEntryExt,
        };
    }
}
