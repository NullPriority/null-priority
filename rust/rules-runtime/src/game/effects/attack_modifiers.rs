//! Modifiers that depend on current combat assignments and a committed attack receipt.

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::combat::{self, AttackRecipient, CombatEvent};
use crate::game::events::{self, EventKind, TriggerContext};
use crate::game::layers::{self, Modifier};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

pub(super) fn modify_attackers_with_artifact_entry_bonus(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subtype: &str,
    base: &Modifier,
    bonus: &Modifier,
) -> Result<EffectProgress, Error> {
    let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context else {
        return Err(invalid_state("attacker modifier lacks its declaration"));
    };
    let committed = events::event_at(state, declaration).and_then(|row| match &row.kind {
        EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. }) =>
            batch.members.get(member as usize),
        _ => None,
    });
    if entry.object.source != Some(attacker) || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration)
        || !committed.is_some_and(|row| row.facts.reference == attacker && row.recipient == recipient)
    {
        return Err(invalid_state("attacker modifier differs from its original declaration"));
    }

    let mut recipients = Vec::new();
    for candidate in combat::current_attackers(state) {
        if layers::current_characteristics(state, catalog, candidate)
            .map_err(|error| effect_error(entry, error))?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            recipients.push(candidate);
        }
    }
    if recipients.is_empty() {
        return Ok(completed(false));
    }
    layers::add_until_end_of_turn_set(state, catalog, &recipients, base.clone())?;
    let entered = events::journal(state).iter().rev().take_while(|row|
        !matches!(row.kind, EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan { .. })))
        .any(|row| matches!(&row.kind, EventKind::ZoneChanged {
            origin, destination: crate::game::state::Zone::Battlefield, to: Some(object),
            entry: Some(facts), ..
        } if *origin != crate::game::state::Zone::Battlefield && facts.reference == *object
            && facts.controller == entry.object.controller && facts.has_type(CardType::Artifact)
            && facts.subtypes.iter().any(|candidate| candidate.eq_ignore_ascii_case(subtype))));
    if entered {
        let tapped: Vec<_> = recipients.iter().copied()
            .filter(|&object| state.object(object).is_ok_and(|card| card.tapped)).collect();
        if !tapped.is_empty() {
            events::commit_public_tap_state_snapshot(state, catalog, &tapped, false)
                .map_err(|error| effect_error(entry, error))?;
        }
        layers::add_until_end_of_turn_set(state, catalog, &recipients, bonus.clone())?;
    }
    Ok(completed(true))
}

pub(super) fn other_creatures_attacking_opponents(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    modifier: &Modifier,
) -> Result<EffectProgress, Error> {
    let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context else {
        return Err(invalid_state("attack modifier lacks a committed attachment attack"));
    };
    let Some(source) = entry.object.source else {
        return Err(invalid_state("attack modifier lacks its Aura source"));
    };
    let row = events::event_at(state, declaration).and_then(|row| match &row.kind {
        EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. }) =>
            batch.members.get(member as usize),
        _ => None,
    });
    let controller = entry.object.controller;
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == declaration)
        || !row.is_some_and(|row| row.facts.reference == attacker && row.recipient == recipient
            && row.attached_attack_sources.contains(&(source, controller)))
    {
        return Err(invalid_state("attack modifier differs from its committed attachment attack"));
    }

    let mut recipients = Vec::new();
    for candidate in combat::current_attackers(state).filter(|&candidate| candidate != attacker) {
        let Some(AttackRecipient::Player(defender)) = combat::attack_recipient(state, candidate) else {
            continue;
        };
        if defender != controller && state.player(defender).is_ok_and(|player| player.in_game)
            && layers::current_characteristics(state, catalog, candidate)
                .map_err(|error| effect_error(entry, error))?
                .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            recipients.push(candidate);
        }
    }
    if recipients.is_empty() {
        return Ok(completed(false));
    }
    layers::add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
    Ok(completed(true))
}
