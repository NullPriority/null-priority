//! Bind one resolving instruction to exact current or sealed identities.

use super::{effect_error, invalid_state};
use crate::game::actions::TargetContext;
use crate::game::artifacts::Catalog;
use crate::game::combat::AttackRecipient;
use crate::game::events::{self, DamageSource, DamageTarget, PaidDepartureKind, TriggerContext};
use crate::game::scheduler::{StackEntry, StackKind, stack};
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};

pub(super) fn target_context(entry: &StackEntry) -> TargetContext {
    TargetContext {
        actor: entry.object.controller,
        source: entry.object.source,
        source_stack: Some(entry.id),
    }
}

/// The scheduler ran target legality at resolution start. Later instructions
/// retain the same target even if an earlier instruction granted it hexproof.
/// A target that ceases to exist can still make an individual instruction skip.
pub(super) fn current_bound_target(
    state: &State,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<Target>, Error> {
    let target = *entry
        .object
        .targets
        .get(slot)
        .ok_or_else(|| invalid_state("missing announced instruction target"))?;
    let exists = match target {
        Target::Object { object } => state
            .object(object)
            .is_ok_and(|card| !card.phased_out && card.zone != Zone::Outside),
        Target::Player { seat } => state.player(seat).is_ok_and(|player| player.in_game),
        Target::Stack { stack: id } => stack(state).iter().any(|candidate| candidate.id == id),
    };
    Ok(exists.then_some(target))
}

/// The only admitted two-role damage body is a single instruction. Each
/// target can become independently illegal during the opponents' response.
pub(super) fn legal_damage_object(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    slot: usize,
) -> Result<Option<ObjectRef>, Error> {
    let ability = super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("creature damage has no declared target domains"))?;
    let requirement = super::target_bindings(Some(ability), entry)?
        .get(slot)
        .copied()
        .ok_or_else(|| invalid_state("creature damage has no declared target slot"))?;
    let Some(target @ Target::Object { object }) = current_bound_target(state, entry, slot)? else {
        return Ok(None);
    };
    let legal = crate::game::actions::target_is_legal(
        state,
        catalog,
        target_context(entry),
        requirement,
        &target,
    )?;
    Ok(legal.then_some(object))
}

fn paid_receipt_matches_frame(
    paid: &crate::game::artifacts::cost::PaidCostReceipt,
    entry: &StackEntry,
) -> bool {
    paid.payer == entry.object.controller
        && entry.object.program.ability.as_deref() == Some(paid.ability.as_str())
}

fn sealed_damage_matches_source(
    sealed: DamageSource,
    source: ObjectRef,
    controller: crate::game::state::SeatId,
) -> bool {
    sealed.object == Some(source) && sealed.controller == controller
}

pub(super) fn source_facts(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<DamageSource>, Error> {
    let Some(source) = entry.object.source else {
        return Ok(None);
    };
    let sealed = if entry.object.kind == StackKind::ActivatedAbility {
        if let Some(paid) = &entry.paid_cost {
            if paid.announced_source != source || !paid_receipt_matches_frame(paid, entry) {
                return Err(invalid_state(
                    "activation damage seal belongs to another source or payment",
                ));
            }
            if let Some(payment) = paid.departure_for_source() {
                if payment.object != source {
                    return Err(invalid_state(
                        "activation source sacrifice names a different object",
                    ));
                }
                let receipt = events::paid_departure(
                    state,
                    source,
                    payment.departure_event,
                    paid.payer,
                    &paid.ability,
                    payment.slot,
                    PaidDepartureKind::Sacrifice,
                )
                .map_err(|error| effect_error(entry, error))?;
                receipt.damage_source().or(paid.source_damage)
            } else {
                paid.source_damage
            }
        } else {
            None
        }
    } else {
        entry.trigger_source_damage
    };
    events::damage_source_for_resolution(state, catalog, source, sealed)
        .map_err(|error| effect_error(entry, error))
}

/// A retained stat belongs to the old announced object and the real movement.
pub(super) fn prior_zone_target<'a>(
    state: &'a State,
    entry: &StackEntry,
    slot: usize,
) -> Result<&'a events::DepartureReceipt, Error> {
    prior_zone_target_in(state, entry, slot, Zone::Battlefield)
}

pub(super) fn prior_zone_target_in<'a>(
    state: &'a State,
    entry: &StackEntry,
    slot: usize,
    origin: Zone,
) -> Result<&'a events::DepartureReceipt, Error> {
    let Some(Target::Object { object }) = entry.object.targets.get(slot) else {
        return Err(invalid_state(
            "prior zone result has no matching announced object",
        ));
    };
    events::departure(state, *object)
        .filter(|receipt| {
            receipt.before.object == *object
                && receipt.before.origin == origin
                && receipt.cause == events::DepartureCause::Move
        })
        .ok_or_else(|| invalid_state("prior zone result has no matching committed departure"))
}

pub(super) fn live_battlefield_source(state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    entry.object.source.filter(|source| {
        state
            .object(*source)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    })
}

pub(super) fn validate_tapped_controller_source(entry: &StackEntry) -> Result<(), Error> {
    let authenticated = match (
        &entry.trigger_context,
        entry.object.source,
        entry.trigger_source_damage,
    ) {
        (TriggerContext::Tap { event }, Some(source), Some(sealed)) => {
            entry
                .trigger_occurrence
                .is_some_and(|receipt| receipt.cause == *event)
                && sealed_damage_matches_source(sealed, source, entry.object.controller)
        }
        _ => false,
    };
    if !authenticated || entry.object.kind != StackKind::TriggeredAbility {
        return Err(invalid_state(
            "controller damage has no matching committed tap occurrence",
        ));
    }
    Ok(())
}

pub(super) fn validate_targeted_damage_source(entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind == StackKind::Spell {
        return Ok(());
    }
    if entry.object.kind == StackKind::ActivatedAbility {
        if !entry.paid_cost.as_ref().is_some_and(|receipt| {
            receipt.source_damage.is_some_and(|seal| {
                entry.object.source.is_some_and(|source| {
                    sealed_damage_matches_source(seal, source, entry.object.controller)
                })
            })
        }) {
            return Err(invalid_state(
                "activated damage lacks its exact pre-cost source",
            ));
        }
        return Ok(());
    }
    let source_matches = match (
        &entry.trigger_context,
        entry.object.source,
        entry.trigger_source_damage,
    ) {
        (
            TriggerContext::Entry { permanent }
            | TriggerContext::SubscribedZone {
                subject: permanent, ..
            },
            Some(source),
            Some(sealed),
        ) => {
            *permanent == source
                && sealed_damage_matches_source(sealed, source, entry.object.controller)
        }
        _ => false,
    };
    if entry.object.kind != StackKind::TriggeredAbility
        || !source_matches
        || entry
            .trigger_occurrence
            .and_then(|receipt| receipt.discovery)
            .is_none()
    {
        return Err(invalid_state(
            "targeted damage lost its sealed self-entry source",
        ));
    }
    Ok(())
}

pub(super) fn declared_attack_recipient(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<DamageTarget>, Error> {
    let recipient = events::attack_recipient_for_trigger(state, &entry.trigger_context)
        .map_err(|error| effect_error(entry, error))?;
    Ok(match recipient {
        Some(AttackRecipient::Player(seat))
            if state.player(seat).is_ok_and(|player| player.in_game) =>
        {
            Some(DamageTarget::Player(seat))
        }
        _ => None,
    })
}

/// The mechanic reads an explicit operand after matching the committed cast.
pub(super) fn paid_spell_declaration<'catalog, 'frame>(
    catalog: &'catalog Catalog,
    entry: &'frame StackEntry,
) -> Result<
    (
        &'catalog crate::game::artifacts::cost::CostSpec,
        &'frame crate::game::artifacts::cost::CostDeclaration,
    ),
    Error,
> {
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid_state("paid operand has no authenticated declaration"))?;
    let exact_source = entry.object.source.is_some_and(|source| {
        paid.announced_source.id == source.id
            && paid.announced_source.incarnation.checked_add(1) == Some(source.incarnation)
    });
    if entry.object.kind != StackKind::Spell
        || !exact_source
        || !paid_receipt_matches_frame(paid, entry)
    {
        return Err(invalid_state("paid operand names another resolving spell"));
    }
    let costs = catalog
        .ability(&paid.ability)
        .and_then(|ability| ability.costs.as_ref())
        .ok_or_else(|| invalid_state("paid operand has no corresponding authored cost"))?;
    Ok((costs, &paid.declaration))
}
