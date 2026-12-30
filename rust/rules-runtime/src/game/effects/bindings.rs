//! Bind one resolving instruction to exact current or sealed identities.

use super::{effect_error, invalid_state};
use crate::game::actions::TargetContext;
use crate::game::artifacts::Catalog;
use crate::game::artifacts::cost::CostSlotId;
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
            if paid.announced_source != source
                || paid.payer != entry.object.controller
                || entry.object.program.ability.as_deref() != Some(paid.ability.as_str())
            {
                return Err(invalid_state(
                    "activation damage seal belongs to another source or payment",
                ));
            }
            if let Some(payment) = &paid.source_payment {
                if payment.object != source || payment.slot != CostSlotId::SOURCE {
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
                    CostSlotId::SOURCE,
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

pub(super) fn live_battlefield_source(state: &State, entry: &StackEntry) -> Option<ObjectRef> {
    entry.object.source.filter(|source| {
        state
            .object(*source)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    })
}

pub(super) fn validate_targeted_damage_source(entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind == StackKind::Spell {
        return Ok(());
    }
    if entry.object.kind == StackKind::ActivatedAbility {
        if !entry.paid_cost.as_ref().is_some_and(|receipt| {
            receipt.source_damage.is_some_and(|seal| {
                seal.object == entry.object.source && seal.controller == entry.object.controller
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
        (TriggerContext::Entry { permanent }, Some(source), Some(sealed)) => {
            *permanent == source
                && sealed.object == Some(source)
                && sealed.controller == entry.object.controller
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
