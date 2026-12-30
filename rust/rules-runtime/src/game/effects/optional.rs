//! Resume a closed yes/no instruction or optional resolution mana payment
//! using the ordinary effect cursor and shared anchor validation.

use super::{InstructionOutcome, invalid_state};
use crate::game::actions::{ResolutionManaRequest, ResolutionPaymentAnswer};
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::recipient::OptionalControlled;
use crate::game::artifacts::{ManaCost, RecipientRef};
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

/// Shared resolution anchor check for optional effect and optional mana prompts.
pub(crate) fn optional_choice_anchor(entry: &StackEntry) -> Result<(StackId, usize), Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "optional instruction has not reached resolution preflight",
        ));
    }
    Ok((entry.id, entry.instruction))
}

/// Shared actor validation for `OptionalControlled` instructions.
pub(crate) fn validate_optional_actor(
    entry: &StackEntry,
    operation: &OptionalControlled,
    actor: SeatId,
) -> Result<(), Error> {
    if operation.actor == RecipientRef::Controller && actor != entry.object.controller {
        return Err(invalid_state(
            "optional offer no longer identifies this unresolved instruction",
        ));
    }
    Ok(())
}

/// Build an anchored resolution-time mana payment request (e.g. Echo,
/// CounterUnlessPaid, or optional fixed mana payment instructions).
#[allow(dead_code)]
pub(crate) fn prepare_optional_mana(
    entry: &StackEntry,
    payer: SeatId,
    price: &ManaCost,
    target_spell: Option<StackId>,
) -> Result<ResolutionManaRequest, Error> {
    let (resolving, _) = optional_choice_anchor(entry)?;
    if target_spell == Some(resolving) {
        return Err(invalid_state(
            "optional mana payment cannot target its own resolution",
        ));
    }
    Ok(ResolutionManaRequest {
        resolving,
        payer,
        price: price.clone(),
        target_spell,
    })
}

/// Validate that a held resolution mana request still anchors the exact active
/// instruction, payer, authored price, and optional target spell.
#[allow(dead_code)]
pub(crate) fn validate_optional_mana(
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    expected_payer: SeatId,
    expected_price: &ManaCost,
    expected_target: Option<StackId>,
    error_detail: &'static str,
) -> Result<(), Error> {
    let (resolving, _) = optional_choice_anchor(entry)?;
    if request.resolving != resolving
        || request.payer != expected_payer
        || &request.price != expected_price
        || request.target_spell != expected_target
    {
        return Err(invalid_state(error_detail));
    }
    Ok(())
}

/// Map a committed resolution mana answer onto `OptionalAnswer`.
/// Callers with "unless paid" semantics invert the branch.
#[allow(dead_code)]
pub(crate) fn answer_from_mana(answer: &ResolutionPaymentAnswer) -> OptionalAnswer {
    match answer {
        ResolutionPaymentAnswer::Paid(_) => OptionalAnswer::Apply,
        ResolutionPaymentAnswer::Declined => OptionalAnswer::Decline,
    }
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
        let (stack, parent) = optional_choice_anchor(entry)?;
        if !operation.has_closed_body() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "optional instruction requires the closed controller choice and one supported free child",
            ));
        }
        validate_optional_actor(entry, operation, actor)?;
        Ok(Self {
            stack,
            parent,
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
        if self != Self::prepare(entry, operation, self.actor)? {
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
