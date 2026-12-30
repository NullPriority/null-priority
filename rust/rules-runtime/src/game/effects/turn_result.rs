//! Bind extra turns only to the admitted immutable resolving recipient.

use super::{bindings, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation, RecipientRef};
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, State};
use crate::game::wire::{Error, Target};

pub(crate) fn extra_turn_beneficiary(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    let Operation::ExtraTurn { recipient } = path::operation_at(catalog, entry, authored)? else {
        return Err(invalid_state("extra turn has no exact authored operation"));
    };
    beneficiary(state, entry, recipient)
}

pub(crate) fn turn_skip_beneficiary(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    authored: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    let Operation::SkipNextTurn { recipient } = path::operation_at(catalog, entry, authored)?
    else {
        return Err(invalid_state("turn skip has no exact authored operation"));
    };
    beneficiary(state, entry, recipient)
}

fn beneficiary(
    state: &State,
    entry: &StackEntry,
    recipient: &RecipientRef,
) -> Result<Option<SeatId>, Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "extra turn has not passed resolution preflight",
        ));
    }
    match recipient {
        RecipientRef::Controller => Ok(state
            .player(entry.object.controller)
            .ok()
            .filter(|player| player.in_game)
            .map(|player| player.id)),
        RecipientRef::AnnouncedTarget { slot } => {
            match bindings::current_bound_target(state, entry, usize::from(*slot))? {
                Some(Target::Player { seat }) => Ok(Some(seat)),
                None => Ok(None),
                _ => Err(invalid_state(
                    "extra turn requires an announced player recipient",
                )),
            }
        }
        _ => Err(invalid_state(
            "extra turn lacks a supported recipient binding",
        )),
    }
}
