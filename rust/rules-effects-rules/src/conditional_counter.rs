//! Preserve the exact target and its actual payer across an unless-pay hold,
//! and evaluate counter-count conditions on live battlefield permanents.

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state,
    pending_effect,
};
use crate::host::{EffectsRulesHost, ResolutionManaRequest, ResolutionPaymentAnswer};
use np_card_program::artifacts::{CounterKind, ManaCost};
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use np_rules_state_data::events::EventKind;
use np_rules_state_data::scheduler::{SchedulerEvent, StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{Error, Selection, Target};

/// Explicit outcome of a resolved `CounterUnlessPaid` prompt.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterPaymentOutcome {
    Paid,
    Countered,
    Skipped,
}

fn target(
    state: &State,
    resolving: &StackEntry,
    slot: usize,
) -> Result<Option<(StackId, SeatId)>, Error> {
    let Some(target) = resolving.object.targets.get(slot).copied() else {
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
    let Some(affected) = state.scheduler.stack.as_slice()
        .iter()
        .find(|entry| entry.id == stack)
    else {
        return Ok(None);
    };
    // Only the hand activation can address a nonspell item. The actual
    // price and program are verified again by the shared payment window.
    if affected.object.kind != StackKind::Spell && resolving.object.kind != StackKind::ActivatedAbility {
        return Err(invalid_state("conditional counter did not bind a spell or channel target"));
    }
    Ok(Some((stack, affected.object.controller)))
}

pub fn dynamic_amount(
    host: &dyn EffectsRulesHost,
    state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize,
    amount: &np_card_program::artifacts::quantity::AmountExpr,
) -> Result<u32, Error> {
    use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
    if matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX)) {
        return paid_announced_x_for_counter(catalog, entry);
    }
    if !matches!(amount, AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue)) {
        return Err(invalid_state("unsupported counter payment dynamic amount"));
    }
    let Some((stack, _)) = target(state, entry, slot)? else { return Ok(0); };
    let affected = state.scheduler.stack.as_slice().iter().find(|candidate|
        candidate.id == stack && candidate.object.kind == StackKind::Spell
    ).ok_or_else(|| invalid_state("mana-value counter payment lost its spell target"))?;
    let source = affected.object.source
        .ok_or_else(|| invalid_state("mana-value counter payment lost its spell source"))?;
    host.printed_mana_value(state, catalog, source)?
        .ok_or_else(|| invalid_state("mana-value counter payment lacks the live spell price"))
}

fn paid_announced_x_for_counter(catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
    use np_card_program::artifacts::AbilityKind;
    use np_card_program::artifacts::activation::ActivationResult;

    if entry.is_copy && entry.object.kind == StackKind::Spell {
        return Err(invalid_state("unsupported counter payment dynamic amount"));
    }
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid_state("paid operand has no authenticated declaration"))?;
    if entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
        || entry.object.controller != paid.payer
    {
        return Err(invalid_state("paid operand names a different frame"));
    }
    let costs = match entry.object.kind {
        StackKind::Spell => {
            let exact_source = entry.object.source.is_some_and(|source| {
                paid.announced_source.id == source.id
                    && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation)
            });
            if !exact_source {
                return Err(invalid_state("paid operand names a different frame"));
            }
            let card = catalog
                .card(&entry.object.program.card)
                .ok_or_else(|| invalid_state("paid spell lacks its card definition"))?;
            let ability = card
                .all_face_abilities()
                .find(|a| a.id == paid.ability)
                .ok_or_else(|| invalid_state("paid spell lacks its authored ability"))?;
            ability.costs.as_ref()
        }
        StackKind::ActivatedAbility => {
            if catalog.schema_version() < 6
                || entry.object.source != Some(paid.announced_source)
                || paid.default_destination.is_some()
                || paid.granted_play.is_some()
            {
                return Err(invalid_state("activated X names a different payment or source"));
            }
            let ability = catalog
                .card(&entry.object.program.card)
                .and_then(|card| card.abilities.iter().find(|a| a.id == paid.ability))
                .ok_or_else(|| invalid_state("activated X lacks its authored ability"))?;
            if !matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack)
            {
                return Err(invalid_state("activated X requires a stack activation"));
            }
            ability.costs.as_ref()
        }
        _ => return Err(invalid_state("unsupported counter payment dynamic amount")),
    };
    let costs = costs
        .filter(|cost| cost.x_units > 0 || cost.loyalty_x || cost.has_announced_x_life() || cost.announced_x_objects)
        .ok_or_else(|| invalid_state("X amount lacks its authored variable cost"))?;
    if costs.loyalty_x {
        match (paid.declaration.announced_x, paid.counter) {
            (Some(0), None) => {}
            (Some(x), Some(receipt))
                if x > 0
                    && receipt.amount == x
                    && receipt.object == paid.announced_source
                    && receipt.counter == CounterKind::Loyalty => {}
            _ => return Err(invalid_state("Loyalty X differs from its paid removal")),
        }
    }
    paid.declaration
        .announced_x
        .ok_or_else(|| invalid_state("X quantity is missing its announced value"))
}

pub fn generic_price(generic_amount: u32) -> Result<ManaCost, Error> {
    let generic = u16::try_from(generic_amount)
        .map_err(|_| invalid_state("conditional counter generic price exceeds u16 range"))?;
    Ok(ManaCost {
        generic,
        colored: [0; 6],
    })
}

pub fn begin(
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
            request: ResolutionManaRequest {
                resolving: entry.id,
                payer,
                price: price.clone(),
                target_spell: Some(stack),
                hybrid_wb: false,
                hybrid_colors: None,
                life_cost: 0,
            },
        },
    ))
}

/// Begin a `CounterUnlessPaid` hold whose generic mana cost was computed dynamically.
/// Per CR 118.5, the player must acknowledge payment even when the price is {0}.
pub use np_card_program::vocabulary::conditional_counter::is_post_counter_power_tax;

pub fn begin_dynamic(
    state: &State,
    entry: &StackEntry,
    slot: usize,
    generic_amount: u32,
) -> Result<EffectProgress, Error> {
    let Some((stack, payer)) = target(state, entry, slot)? else {
        return Ok(completed(false));
    };
    let price = generic_price(generic_amount)?;
    Ok(pending_effect(
        entry,
        PendingInstruction::CounterPayment {
            request: ResolutionManaRequest {
                resolving: entry.id,
                payer,
                price,
                target_spell: Some(stack),
                hybrid_wb: false,
                hybrid_colors: None,
                life_cost: 0,
            },
        },
    ))
}

pub fn validate(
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
    if request.resolving != entry.id
        || request.payer != payer
        || request.target_spell != Some(stack)
        || &request.price != price
    {
        return Err(invalid_state(
            "conditional payment lost the exact target, payer or authored price",
        ));
    }
    Ok(())
}

pub fn validate_dynamic(
    state: &State,
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    slot: usize,
    generic_amount: u32,
) -> Result<(), Error> {
    let price = generic_price(generic_amount)?;
    validate(state, entry, request, slot, &price)
}

/// The active authored operand supplies the destination and child, never
/// the reply. Even a zero announced cost is a voluntary payment here.
pub fn resume_result(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
    result: &np_card_program::artifacts::instruction::CounterPaymentResult,
) -> Result<EffectProgress, Error> {
    use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};

    let stack = request.target_spell.ok_or_else(|| invalid_state("missing counter payment target"))?;
    let paid = match host.commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            host.publish_resolution_mana_paid(
                state,
                catalog,
                entry.id,
                request.payer,
                spent,
                super::cause(entry),
                Some(stack),
            )
            .map_err(|error| effect_error(entry, error))?;
            true
        }
        ResolutionPaymentAnswer::Declined => {
            use np_card_program::artifacts::instruction::CounterPaymentResult;
            let exile = matches!(result, CounterPaymentResult::Exile);
            let record = matches!(result, CounterPaymentResult::Always { .. });
            let countered = host.counter_payment_decline(catalog, state, entry, stack, exile, record)?;
            if !record {
                return Ok(completed(countered));
            }
            false
        }
    };
    if result.effect().is_none() {
        return Ok(completed(paid));
    }
    let live = state.scheduler.stack.as_slice().last().filter(|top| top.id == entry.id)
        .cloned().ok_or_else(|| invalid_state("counter payment lost resolving item"))?;
    let child = InstructionPath::flat(entry.instruction)
        .and_then(|root| root.child(InstructionBranch::Then, 0))
        .ok_or_else(|| invalid_state("counter payment child path overflow"))?;
    host.execute_v4_path(state, catalog, &live, &child)
}

/// Validate the causal answer for a held private choice or replacement
/// within the one permitted follow-up. A paid-only child cannot be restored
/// after a decline, including a failed attempt to counter an uncounterable spell.
pub fn result_due(
    state: &State,
    entry: &StackEntry,
    price: u32,
    paid_only: bool,
) -> bool {
    let [Target::Stack { stack }] = entry.object.targets.as_slice() else { return false };
    let live = state.scheduler.stack.as_slice().iter().find(|item| item.id == *stack);
    if let Some(snapshot) = entry.counter_target_snapshot.as_ref() {
        if paid_only || snapshot.stack != *stack {
            return false;
        }
        if !snapshot.countered {
            return live.is_some_and(|item| item.object.controller == snapshot.controller);
        }
        return live.is_none() && crate::event_reads::journal(state).iter().any(|event| matches!(
            &event.kind, EventKind::Scheduler(SchedulerEvent::StackCountered {
                stack: target, by,
            }) if target == stack && *by == entry.id
        ));
    }
    let Some(target) = live else { return false };
    crate::event_reads::journal(state).iter().any(|event| matches!(
        &event.kind, EventKind::ResolutionManaPaid {
            stack: resolving, payer, spent, target_spell: Some(affected),
        } if *resolving == entry.id && affected == stack && *payer == target.object.controller
            && spent.iter().copied().map(u64::from).sum::<u64>() == u64::from(price)
    ))
}

pub fn resume_outcome(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<CounterPaymentOutcome, Error> {
    let target = request
        .target_spell
        .ok_or_else(|| invalid_state("conditional payment has no authenticated target"))?;
    match host.commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            host.publish_resolution_mana_paid(
                state,
                catalog,
                entry.id,
                request.payer,
                spent,
                super::cause(entry),
                Some(target),
            )
            .map_err(|error| effect_error(entry, error))?;
            Ok(CounterPaymentOutcome::Paid)
        }
        ResolutionPaymentAnswer::Declined => {
            if host.scheduler_counter_stack(catalog, state, entry, target)? {
                Ok(CounterPaymentOutcome::Countered)
            } else {
                Ok(CounterPaymentOutcome::Skipped)
            }
        }
    }
}

pub fn resume(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    match resume_outcome(host, state, catalog, entry, request, selection)? {
        CounterPaymentOutcome::Paid | CounterPaymentOutcome::Countered => Ok(completed(true)),
        CounterPaymentOutcome::Skipped => Ok(completed(false)),
    }
}

/// Count `kind` counters currently on a live, phased-in battlefield permanent.
#[allow(dead_code)]
pub fn count_object_counters(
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
        .get(kind.name())
        .copied()
        .unwrap_or(0))
}

/// Return true iff a live battlefield permanent has at least `minimum` counters of `kind`.
#[allow(dead_code)]
pub fn object_counter_at_least(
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
pub fn source_counter_at_least(
    state: &State,
    entry: &StackEntry,
    kind: CounterKind,
    minimum: u32,
) -> Result<bool, Error> {
    if minimum == 0 {
        return Err(invalid_state("counter threshold must be positive"));
    }
    let Some(source) = entry.object.source.filter(|&o| state.object(o).is_ok_and(|c| c.zone == Zone::Battlefield && !c.phased_out)) else {
        return Ok(false);
    };
    object_counter_at_least(state, source, kind, minimum)
}

/// Evaluate whether an announced object target has at least `minimum` counters of `kind`.
#[allow(dead_code)]
pub fn target_counter_at_least(
    state: &State,
    entry: &StackEntry,
    slot: usize,
    kind: CounterKind,
    minimum: u32,
) -> Result<bool, Error> {
    if minimum == 0 {
        return Err(invalid_state("counter threshold must be positive"));
    }
    let Some(target) = entry.object.targets.get(slot).copied() else {
        return Ok(false);
    };
    let Target::Object { object } = target else {
        return Err(invalid_state(
            "counter condition requires an announced object target",
        ));
    };
    object_counter_at_least(state, object, kind, minimum)
}
