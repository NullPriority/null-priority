//! Follow a completed manual pass through ordinary priority windows.

use crate::priority_authority::{frame_matches_cursor, non_empty_seat};
use crate::{
    PreparedPriorityPass, PriorityControl, PriorityDecisions, PriorityFrame,
    PriorityWindowPlanError, WindowOutcome, plan_priority_window,
};
use _quorune_rules_native::priority::{PriorityFollowup, PriorityPassError};
use serde_json::{Value, value::RawValue};
use std::{collections::BTreeMap, io};

pub struct PriorityReadCursor<'a> {
    pub seat: &'a str,
    pub revision: u64,
    pub event_sequence: u64,
    pub opportunity_sequence: u64,
    pub passes: &'a [String],
}

/// The Rust rules owner supplies one stabilized seat's offers and current
/// state. A seat's controller is determined by the authoritative game state.
pub struct PriorityWindowRead {
    pub frame: PriorityFrame,
    pub offers: Box<RawValue>,
    pub controller: Option<String>,
}

pub struct RecordedPriorityWindow {
    pub seat: String,
    pub outcome: WindowOutcome,
    pub opportunity: Value,
    pub yield_policy: Box<RawValue>,
    pub optimization: BTreeMap<String, u64>,
}

pub struct PriorityContinuation {
    pub stop: PriorityFollowup,
    pub passes: Vec<String>,
    pub opportunity_sequence: u64,
    pub windows: Vec<RecordedPriorityWindow>,
    pub decisions: PriorityDecisions,
    pub(crate) announcements: Vec<crate::GameEvent>,
    pub(crate) base_state_hash: String,
    pub(crate) command_id: String,
    pub(crate) starting_opportunity_sequence: u64,
}

#[derive(Debug)]
pub enum PriorityContinuationError {
    Read(io::Error),
    StaleWindow,
    CounterOverflow,
    Plan(PriorityWindowPlanError),
    Pass(PriorityPassError),
}

impl PreparedPriorityPass {
    pub(crate) fn round_events<'a>(
        &'a self,
        round: &'a PriorityContinuation,
    ) -> impl Iterator<Item = &'a crate::GameEvent> {
        self.events.iter().chain(&round.announcements)
    }

    pub(crate) fn last_pass_event<'a>(
        &'a self,
        round: &'a PriorityContinuation,
    ) -> &'a crate::GameEvent {
        round.announcements.last().unwrap_or(&self.events[1])
    }

    /// Follow empty windows and consented yields in this round. The draft
    /// retains both manual-pass events. Automatic passes with unspent mana
    /// also consume one public event ID. A terminal round hands off to the stack or
    /// turn owner before the server can commit the entire command.
    pub fn continue_round(
        &self,
        committed_opportunity_sequence: u64,
        mut read: impl FnMut(PriorityReadCursor<'_>) -> io::Result<PriorityWindowRead>,
    ) -> Result<PriorityContinuation, PriorityContinuationError> {
        let mut round = self.round.clone();
        let mut followup = self.followup.clone();
        let mut decisions = self.decisions.clone();
        let mut opportunity_sequence = committed_opportunity_sequence;
        let mut windows = Vec::new();
        let pass_event = &self.events[1];
        let mut announcements = Vec::new();
        let mut event_sequence = pass_event.id;
        let mut expected_epoch = self.priority_epoch;
        while let PriorityFollowup::GivePriority(seat) = &followup {
            let cursor = PriorityReadCursor {
                seat,
                revision: self.revision,
                event_sequence,
                opportunity_sequence,
                passes: round.round().passes(),
            };
            let PriorityWindowRead {
                frame,
                offers,
                controller,
            } = read(cursor).map_err(PriorityContinuationError::Read)?;
            if !frame_matches_cursor(
                &frame,
                seat,
                self.revision,
                event_sequence,
                opportunity_sequence,
                pass_event.turn,
                self.step_occurrence,
                &pass_event.phase,
                &pass_event.step,
                pass_event.active_player.as_deref(),
                expected_epoch,
                round.stack_waiting(),
            ) {
                return Err(PriorityContinuationError::StaleWindow);
            }
            expected_epoch = Some(frame.priority_epoch);
            let controller = non_empty_seat(controller.as_deref());
            if controller
                .is_some_and(|ctrl| !round.active_seats().iter().any(|live| live.as_str() == ctrl))
            {
                return Err(PriorityContinuationError::StaleWindow);
            }
            let control = PriorityControl {
                actor_in_game: true,
                controller: controller.filter(|ctrl| *ctrl != seat.as_str()),
            };
            let plan = plan_priority_window(&frame, &offers, control, &decisions)
                .map_err(PriorityContinuationError::Plan)?;
            opportunity_sequence = opportunity_sequence
                .checked_add(1)
                .ok_or(PriorityContinuationError::CounterOverflow)?;
            let needs_pilot = plan.outcome == WindowOutcome::PilotTaskIssued;
            decisions = plan.decisions;
            windows.push(RecordedPriorityWindow {
                seat: seat.clone(),
                outcome: plan.outcome,
                opportunity: plan.opportunity,
                yield_policy: plan.yield_policy,
                optimization: plan.optimization,
            });
            if needs_pilot {
                break;
            }
            let transition = round
                .pass(seat, true)
                .map_err(PriorityContinuationError::Pass)?;
            if let Some(pass) = transition.event {
                event_sequence = event_sequence
                    .checked_add(1)
                    .ok_or(PriorityContinuationError::CounterOverflow)?;
                announcements.push(crate::priority_submission::public_pass_event(
                    pass_event, event_sequence, pass_event.visibility.clone(), pass,
                ));
            }
            followup = transition.followup;
        }
        Ok(PriorityContinuation {
            stop: followup,
            passes: round.round().passes().to_vec(),
            opportunity_sequence,
            windows,
            decisions,
            announcements,
            base_state_hash: self.base_state_hash.clone(),
            command_id: self.command_id.clone(),
            starting_opportunity_sequence: committed_opportunity_sequence,
        })
    }
}
