//! Preserve the exact target and its actual payer across an unless-pay hold.

use super::{
    EffectProgress, PendingInstruction, bindings, completed, effect_error, invalid_state, optional,
    pending_effect,
};
use crate::game::actions::{self, ResolutionManaRequest, ResolutionPaymentAnswer};
use crate::game::artifacts::{Catalog, ManaCost};
use crate::game::events;
use crate::game::scheduler::{self, StackEntry, StackKind};
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{Error, Selection, Target};

fn target(
    state: &State,
    resolving: &StackEntry,
    slot: usize,
) -> Result<Option<(StackId, SeatId)>, Error> {
    let Some(target) = bindings::current_bound_target(state, resolving, slot)? else {
        return Ok(None);
    };
    let Target::Stack { stack } = target else {
        return Err(invalid_state(
            "conditional counter requires its exact announced spell",
        ));
    };
    if stack == resolving.id {
        return Err(invalid_state(
            "conditional counter cannot name its own resolution",
        ));
    }
    let Some(affected) = scheduler::stack(state)
        .iter()
        .find(|entry| entry.id == stack)
    else {
        return Ok(None);
    };
    if affected.object.kind != StackKind::Spell {
        return Err(invalid_state("conditional counter did not bind a spell"));
    }
    Ok(Some((stack, affected.object.controller)))
}

pub(super) fn begin(
    state: &State,
    entry: &StackEntry,
    slot: usize,
    price: &ManaCost,
) -> Result<EffectProgress, Error> {
    let Some((stack, payer)) = target(state, entry, slot)? else {
        return Ok(completed(false));
    };
    Ok(pending_effect(
        entry,
        PendingInstruction::CounterPayment {
            request: optional::prepare_optional_mana(entry, payer, price, Some(stack))?,
        },
    ))
}

pub(super) fn validate(
    state: &State,
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    slot: usize,
    price: &ManaCost,
) -> Result<(), Error> {
    let Some((stack, payer)) = target(state, entry, slot)? else {
        return Err(invalid_state(
            "conditional payment lost the exact target, payer or authored price",
        ));
    };
    optional::validate_optional_mana(
        entry,
        request,
        payer,
        price,
        Some(stack),
        "conditional payment lost the exact target, payer or authored price",
    )
}

pub(super) fn resume(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    let target = request
        .target_spell
        .ok_or_else(|| invalid_state("conditional payment has no authenticated target"))?;
    match actions::commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            events::publish_resolution_mana_paid(
                state,
                entry.id,
                request.payer,
                spent,
                super::cause(entry),
                request.target_spell,
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        ResolutionPaymentAnswer::Declined => Ok(completed(scheduler::counter_stack(
            catalog, state, entry, target,
        )?)),
    }
}
