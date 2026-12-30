//! Resume a closed yes/no instruction using the ordinary effect cursor.

use super::{InstructionOutcome, invalid_state};
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::recipient::OptionalControlled;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, StackId};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// The scheduler's existing scoped choice decoder supplies this closed reply.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum OptionalAnswer {
    Apply,
    Decline,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalRequest {
    stack: StackId,
    parent: usize,
    actor: SeatId,
}

impl OptionalRequest {
    pub(crate) fn prepare(
        entry: &StackEntry,
        operation: &OptionalControlled,
        actor: SeatId,
    ) -> Result<Self, Error> {
        if !entry.targets_checked {
            return Err(invalid_state(
                "optional instruction has not reached resolution preflight",
            ));
        }
        if !operation.has_closed_body() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional instruction requires the closed controller choice and one supported free child",
            ));
        }
        Ok(Self {
            stack: entry.id,
            parent: entry.instruction,
            actor,
        })
    }

    pub(crate) fn actor(self) -> SeatId {
        self.actor
    }

    pub(crate) fn validate(
        self,
        entry: &StackEntry,
        operation: &OptionalControlled,
    ) -> Result<(), Error> {
        let requires_controller =
            operation.actor == crate::game::artifacts::RecipientRef::Controller;
        if self != Self::prepare(entry, operation, self.actor)?
            || requires_controller && self.actor != entry.object.controller
        {
            return Err(invalid_state(
                "optional offer no longer identifies this unresolved instruction",
            ));
        }
        Ok(())
    }

    /// Decline completes the parent. Apply starts its only child at cursor zero.
    /// External pilot/decision/offer/revision checks remain in scheduler.
    pub(crate) fn choose(
        self,
        entry: &StackEntry,
        operation: &OptionalControlled,
        answer: OptionalAnswer,
    ) -> Result<Option<OptionalBranch>, Error> {
        self.validate(entry, operation)?;
        Ok(match answer {
            OptionalAnswer::Apply => Some(OptionalBranch {
                request: self,
                next_child: 0,
            }),
            OptionalAnswer::Decline => None,
        })
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct OptionalBranch {
    request: OptionalRequest,
    next_child: usize,
}

impl OptionalBranch {
    /// The parent remains on the same stack cursor while its child is running.
    /// Resolve the borrowed child through the existing instruction executor.
    pub(crate) fn instruction<'a>(
        self,
        entry: &StackEntry,
        operation: &'a OptionalControlled,
    ) -> Result<&'a Operation, Error> {
        self.request.validate(entry, operation)?;
        operation
            .body
            .get(self.next_child)
            .ok_or_else(|| invalid_state("optional continuation has no current child"))
    }

    /// Consume this cursor after the ordinary executor reports a committed step.
    /// A pending nested choice keeps this cursor unchanged in its continuation.
    /// The return of None lets scheduler advance the parent exactly once.
    pub(crate) fn committed_child(
        mut self,
        entry: &StackEntry,
        operation: &OptionalControlled,
        result: InstructionOutcome,
    ) -> Result<Option<Self>, Error> {
        self.instruction(entry, operation)?;
        if !matches!(
            result,
            InstructionOutcome::Applied | InstructionOutcome::Skipped
        ) {
            return Err(invalid_state(
                "optional child did not complete its instruction",
            ));
        }
        self.next_child += 1;
        Ok((self.next_child < operation.body.len()).then_some(self))
    }
}
