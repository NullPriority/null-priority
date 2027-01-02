//! Modifiers that depend on current combat assignments and a committed attack receipt.
use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::{CardType, Catalog};
use crate::combat::{AttackRecipient, CombatEvent};
use crate::compat::CharacteristicFactsAccessExt as _;
use crate::events::{EventKind, TriggerContext};
use crate::host::{EffectsPermanentsHost, Modifier};
use crate::scheduler::{SchedulerEvent, StackEntry};
use crate::state::{State, Zone};
use crate::wire::Error;

pub fn modify_attackers_with_artifact_entry_bonus(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str, base: &Modifier, bonus: &Modifier) -> Result<EffectProgress, Error> {
    let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context else {
        return Err(invalid_state("attacker modifier lacks its declaration"));
    };
    let committed = host.event_at(state, declaration).and_then(|row| match &row.kind {
        EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. }) => batch.members.get(member as usize),
        _ => None,
    });
    if entry.object.source != Some(attacker) || !entry.trigger_occurrence.is_some_and(|r| r.cause == declaration)
        || !committed.is_some_and(|row| row.facts.reference == attacker && row.recipient == recipient)
    { return Err(invalid_state("attacker modifier differs from its original declaration")); }
    let mut recipients = Vec::new();
    for candidate in host.current_attackers(state) {
        if host.current_characteristics(state, catalog, candidate).map_err(|e| effect_error(entry, e))?.is_some_and(|f| f.has_type(CardType::Creature)) {
            recipients.push(candidate);
        }
    }
    if recipients.is_empty() { return Ok(completed(false)); }
    host.add_until_end_of_turn_set(state, catalog, &recipients, base.clone())?;
    let entered = host.journal(state).iter().rev()
        .take_while(|row| !matches!(row.kind, EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })))
        .any(|row| matches!(&row.kind, EventKind::ZoneChanged { origin, destination: Zone::Battlefield, to: Some(object), entry: Some(facts), .. }
            if *origin != Zone::Battlefield && facts.reference == *object && facts.controller == entry.object.controller
                && facts.has_type(CardType::Artifact) && facts.subtypes.iter().any(|c| c.eq_ignore_ascii_case(subtype))));
    if entered {
        let tapped: Vec<_> = recipients.iter().copied().filter(|&o| state.object(o).is_ok_and(|c| c.tapped)).collect();
        if !tapped.is_empty() {
            host.commit_public_tap_state_snapshot(state, catalog, &tapped, false).map_err(|e| effect_error(entry, e))?;
        }
        host.add_until_end_of_turn_set(state, catalog, &recipients, bonus.clone())?;
    }
    Ok(completed(true))
}

pub fn other_creatures_attacking_opponents(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier) -> Result<EffectProgress, Error> {
    let TriggerContext::Attack { declaration, member, attacker, recipient } = entry.trigger_context else {
        return Err(invalid_state("attack modifier lacks a committed attachment attack"));
    };
    let Some(source) = entry.object.source else { return Err(invalid_state("attack modifier lacks its Aura source")); };
    let row = host.event_at(state, declaration).and_then(|row| match &row.kind {
        EventKind::Combat(CombatEvent::AttackersDeclared { declaration: Some(batch), .. }) => batch.members.get(member as usize),
        _ => None,
    });
    let controller = entry.object.controller;
    if !entry.trigger_occurrence.is_some_and(|r| r.cause == declaration)
        || !row.is_some_and(|r| r.facts.reference == attacker && r.recipient == recipient && r.attached_attack_sources.contains(&(source, controller)))
    { return Err(invalid_state("attack modifier differs from its committed attachment attack")); }
    let mut recipients = Vec::new();
    for candidate in host.current_attackers(state).into_iter().filter(|&c| c != attacker) {
        let Some(AttackRecipient::Player(defender)) = host.attack_recipient(state, candidate) else { continue; };
        if defender != controller && state.player(defender).is_ok_and(|p| p.in_game)
            && host.current_characteristics(state, catalog, candidate).map_err(|e| effect_error(entry, e))?.is_some_and(|f| f.has_type(CardType::Creature))
        { recipients.push(candidate); }
    }
    if recipients.is_empty() { return Ok(completed(false)); }
    host.add_until_end_of_turn_set(state, catalog, &recipients, modifier.clone())?;
    Ok(completed(true))
}
