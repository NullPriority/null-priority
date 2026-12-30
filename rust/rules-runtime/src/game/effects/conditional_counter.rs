//! Preserve the exact target and its actual payer across an unless-pay hold,
//! and evaluate counter-count conditions on live battlefield permanents.

use super::{
    EffectProgress, PendingInstruction, bindings, completed, effect_error, invalid_state, optional,
    pending_effect,
};
use crate::game::actions::{self, ResolutionManaRequest, ResolutionPaymentAnswer};
use crate::game::artifacts::{Catalog, CounterKind, ManaCost};
use crate::game::events;
use crate::game::scheduler::{self, StackEntry, StackKind};
use crate::game::state::{ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{Error, Selection, Target};

/// Explicit outcome of a resolved `CounterUnlessPaid` prompt.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum CounterPaymentOutcome {
    Paid,
    Countered,
    Skipped,
}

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

fn generic_price(generic_amount: u32) -> Result<ManaCost, Error> {
    let generic = u16::try_from(generic_amount)
        .map_err(|_| invalid_state("conditional counter generic price exceeds u16 range"))?;
    Ok(ManaCost {
        generic,
        colored: [0; 6],
    })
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

/// Begin a `CounterUnlessPaid` hold whose generic mana cost was computed dynamically.
/// Per CR 118.5, a dynamic price of {0} is automatically satisfied without countering.
#[allow(dead_code)]
pub(super) fn begin_dynamic(
    state: &State,
    entry: &StackEntry,
    slot: usize,
    generic_amount: u32,
) -> Result<EffectProgress, Error> {
    let Some((stack, payer)) = target(state, entry, slot)? else {
        return Ok(completed(false));
    };
    if generic_amount == 0 {
        return Ok(completed(true));
    }
    let price = generic_price(generic_amount)?;
    Ok(pending_effect(
        entry,
        PendingInstruction::CounterPayment {
            request: optional::prepare_optional_mana(entry, payer, &price, Some(stack))?,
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

#[allow(dead_code)]
pub(super) fn validate_dynamic(
    state: &State,
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    slot: usize,
    generic_amount: u32,
) -> Result<(), Error> {
    if generic_amount == 0 {
        return Err(invalid_state(
            "dynamic conditional payment cannot hold a zero mana price",
        ));
    }
    let price = generic_price(generic_amount)?;
    validate(state, entry, request, slot, &price)
}

pub(super) fn resume_outcome(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<CounterPaymentOutcome, Error> {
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
            Ok(CounterPaymentOutcome::Paid)
        }
        ResolutionPaymentAnswer::Declined => {
            if scheduler::counter_stack(catalog, state, entry, target)? {
                Ok(CounterPaymentOutcome::Countered)
            } else {
                Ok(CounterPaymentOutcome::Skipped)
            }
        }
    }
}

pub(super) fn resume(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    match resume_outcome(state, catalog, entry, request, selection)? {
        CounterPaymentOutcome::Paid | CounterPaymentOutcome::Countered => Ok(completed(true)),
        CounterPaymentOutcome::Skipped => Ok(completed(false)),
    }
}

/// Count `kind` counters currently on a live, phased-in battlefield permanent.
#[allow(dead_code)]
pub(super) fn count_object_counters(
    state: &State,
    object: ObjectRef,
    kind: CounterKind,
) -> Result<u32, Error> {
    let Ok(card) = state.object(object) else {
        return Ok(0);
    };
    if card.zone != Zone::Battlefield || card.phased_out {
        return Ok(0);
    }
    Ok(card
        .counters
        .get(events::counter_name(kind))
        .copied()
        .unwrap_or(0))
}

/// Return true iff a live battlefield permanent has at least `minimum` counters of `kind`.
#[allow(dead_code)]
pub(super) fn object_counter_at_least(
    state: &State,
    object: ObjectRef,
    kind: CounterKind,
    minimum: u32,
) -> Result<bool, Error> {
    if minimum == 0 {
        return Err(invalid_state("counter threshold must be positive"));
    }
    Ok(count_object_counters(state, object, kind)? >= minimum)
}

/// Evaluate whether `entry`'s live battlefield source has at least `minimum` counters of `kind`.
#[allow(dead_code)]
pub(super) fn source_counter_at_least(
    state: &State,
    entry: &StackEntry,
    kind: CounterKind,
    minimum: u32,
) -> Result<bool, Error> {
    if minimum == 0 {
        return Err(invalid_state("counter threshold must be positive"));
    }
    let Some(source) = bindings::live_battlefield_source(state, entry) else {
        return Ok(false);
    };
    object_counter_at_least(state, source, kind, minimum)
}

/// Evaluate whether an announced object target has at least `minimum` counters of `kind`.
#[allow(dead_code)]
pub(super) fn target_counter_at_least(
    state: &State,
    entry: &StackEntry,
    slot: usize,
    kind: CounterKind,
    minimum: u32,
) -> Result<bool, Error> {
    if minimum == 0 {
        return Err(invalid_state("counter threshold must be positive"));
    }
    let Some(target) = bindings::current_bound_target(state, entry, slot)? else {
        return Ok(false);
    };
    let Target::Object { object } = target else {
        return Err(invalid_state(
            "counter condition requires an announced object target",
        ));
    };
    object_counter_at_least(state, object, kind, minimum)
}
