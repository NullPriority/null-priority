//! Bind one resolving instruction to exact current or sealed identities.

use super::{event_error, invalid_state};
use crate::game::actions::TargetContext;
use crate::game::artifacts::Catalog;
use crate::game::combat::AttackRecipient;
use crate::game::events::{self, DamageSource, DamageTarget, TriggerContext};
use crate::game::scheduler::{StackEntry, StackKind, stack};
use crate::game::state::{State, Zone};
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
    events::damage_source_for_resolution(state, catalog, source, entry.trigger_source_damage)
        .map_err(|error| event_error(entry, "damage.source", error))
}

pub(super) fn validate_targeted_damage_source(entry: &StackEntry) -> Result<(), Error> {
    if entry.object.kind == StackKind::Spell {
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
        .map_err(|error| event_error(entry, "combat.recipient", error))?;
    Ok(match recipient {
        Some(AttackRecipient::Player(seat))
            if state.player(seat).is_ok_and(|player| player.in_game) =>
        {
            Some(DamageTarget::Player(seat))
        }
        _ => None,
    })
}
