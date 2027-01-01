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
    // Only the hand activation can address a nonspell item. The actual
    // price and program are verified again by the shared payment window.
    if affected.object.kind != StackKind::Spell && resolving.object.kind != StackKind::ActivatedAbility {
        return Err(invalid_state("conditional counter did not bind a spell or channel target"));
    }
    Ok(Some((stack, affected.object.controller)))
}

pub(super) fn dynamic_amount(
    state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize,
    amount: &crate::game::artifacts::quantity::AmountExpr,
) -> Result<u32, Error> {
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    if !matches!(amount, AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue)) {
        return super::amounts::magnitude(state, catalog, entry, amount);
    }
    let Some((stack, _)) = target(state, entry, slot)? else { return Ok(0); };
    let affected = scheduler::stack(state).iter().find(|candidate|
        candidate.id == stack && candidate.object.kind == StackKind::Spell
    ).ok_or_else(|| invalid_state("mana-value counter payment lost its spell target"))?;
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    actions::stack_spell_mana_value(&read, affected)?
        .ok_or_else(|| invalid_state("mana-value counter payment lacks the live spell price"))
}

pub(super) fn generic_price(generic_amount: u32) -> Result<ManaCost, Error> {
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
/// Per CR 118.5, the player must acknowledge payment even when the price is {0}.
pub(in crate::game::effects) fn is_post_counter_power_tax(
    ability: &crate::game::artifacts::AbilityDefinition,
    groups: &[crate::game::artifacts::action_targets::TargetGroup],
) -> bool {
    use crate::game::artifacts::{AbilityKind, CardType, ControllerRelation, CounterKind, ObjectPredicate, Operation};
    use crate::game::artifacts::action_targets::TargetGroup;
    use crate::game::artifacts::quantity::{
        AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity, QueryReduction
    };
    use crate::game::state::Zone;

    matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape() && ability.targets.is_empty()
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
        && groups == TargetGroup::creature_and_optional_counter_spell()
        && matches!(ability.instructions.as_slice(), [
            Operation::AddCountersAmount { target: 0, kind: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) },
            Operation::CounterUnlessPaidAmount { target: 1, result: None,
                amount: AmountExpr::PublicQuery {
                    read: ObjectRead::Current, quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield, reduction: QueryReduction::Maximum(EffectiveStat::Power),
                        predicate,
                    }
                },
            },
        ] if predicate == &ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        })
}

pub(super) fn begin_dynamic(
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

pub(super) fn validate_dynamic(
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
pub(super) fn resume_result(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
    result: &crate::game::artifacts::instruction::CounterPaymentResult,
) -> Result<EffectProgress, Error> {
    use crate::game::artifacts::instruction::CounterPaymentResult;
    use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
    use super::counter_followup::{self, CounterDestination, CounterOutcome};

    let stack = request.target_spell.ok_or_else(|| invalid_state("missing counter payment target"))?;
    let paid = match actions::commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            events::publish_resolution_mana_paid(state, entry.id, request.payer, spent,
                super::cause(entry), Some(stack)).map_err(|error| effect_error(entry, error))?;
            true
        }
        ResolutionPaymentAnswer::Declined => {
            let destination = if matches!(result, CounterPaymentResult::Exile) {
                CounterDestination::Exile
            } else {
                CounterDestination::Graveyard
            };
            let outcome = counter_followup::counter_target_with_destination(
                catalog, state, entry, stack, destination,
            )?;
            let snapshot = match outcome {
                CounterOutcome::Countered { snapshot, .. }
                | CounterOutcome::Uncounterable { snapshot } => snapshot,
                CounterOutcome::Missing => return Err(invalid_state("counter payment target vanished")),
            };
            if !matches!(result, CounterPaymentResult::Always { .. }) {
                return Ok(completed(snapshot.countered));
            }
            counter_followup::record_snapshot(state, entry.id, snapshot)?;
            false
        }
    };
    if result.effect().is_none() {
        return Ok(completed(paid));
    }
    let live = scheduler::stack(state).last().filter(|top| top.id == entry.id)
        .cloned().ok_or_else(|| invalid_state("counter payment lost resolving item"))?;
    let child = InstructionPath::flat(entry.instruction)
        .and_then(|root| root.child(InstructionBranch::Then, 0))
        .ok_or_else(|| invalid_state("counter payment child path overflow"))?;
    super::execute_v4_path(state, catalog, &live, child)
}

/// Validate the causal answer for a held private choice or replacement
/// within the one permitted follow-up. A paid-only child cannot be restored
/// after a decline, including a failed attempt to counter an uncounterable spell.
pub(super) fn result_due(
    state: &State,
    entry: &StackEntry,
    price: u32,
    paid_only: bool,
) -> bool {
    let [Target::Stack { stack }] = entry.object.targets.as_slice() else { return false };
    let live = scheduler::stack(state).iter().find(|item| item.id == *stack);
    if let Some(snapshot) = entry.counter_target_snapshot.as_ref() {
        if paid_only || snapshot.stack != *stack {
            return false;
        }
        if !snapshot.countered {
            return live.is_some_and(|item| item.object.controller == snapshot.controller);
        }
        return live.is_none() && events::journal(state).iter().any(|event| matches!(
            &event.kind, events::EventKind::Scheduler(scheduler::SchedulerEvent::StackCountered {
                stack: target, by,
            }) if target == stack && *by == entry.id
        ));
    }
    let Some(target) = live else { return false };
    events::journal(state).iter().any(|event| matches!(
        &event.kind, events::EventKind::ResolutionManaPaid {
            stack: resolving, payer, spent, target_spell: Some(affected),
        } if *resolving == entry.id && affected == stack && *payer == target.object.controller
            && spent.iter().copied().map(u64::from).sum::<u64>() == u64::from(price)
    ))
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
            events::publish_resolution_mana_paid_with_catalog(
                state,
                catalog,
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
