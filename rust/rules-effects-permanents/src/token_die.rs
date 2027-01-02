//! Resolved d20 results share the normal replacement-aware token creation path.
use super::{EffectProgress, completed, effect_error, invalid_state, tokens};
use crate::artifacts::{CardId, Catalog, token_die::D20TokenResult};
use crate::combat::CombatEvent;
use crate::events::{DamageTarget, EventId, EventKind, TriggerContext};
use crate::host::EffectsPermanentsHost;
use crate::scheduler::{StackEntry, StackKind};
use crate::state::State;
use crate::wire::Error;

const STREAM: &str = "combat-token-d20";
pub use np_card_program::vocabulary::token_die::{admits, admits_self_combat_draw};

fn draw_cause(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<(crate::state::ObjectRef, EventId), Error> {
    let invalid = || invalid_state("d20 draw lost its committed self hit");
    let source = entry.object.source.ok_or_else(invalid)?;
    let occurrence = host.original_trigger_cause(state, entry)?;
    if entry.object.kind != StackKind::TriggeredAbility || (!entry.is_copy
        && !matches!(entry.trigger_context, TriggerContext::Damage { event } if event == occurrence))
        || !host.event_at(state, occurrence).is_some_and(|row| matches!(&row.kind, EventKind::Damage {
            source: actual, target: DamageTarget::Player(_), combat: true, dealt, ..
        } if actual.object == Some(source) && *dealt > 0))
    { return Err(invalid()); }
    Ok((source, super::cause(entry).unwrap_or(occurrence)))
}

pub fn draw_count(host: &dyn EffectsPermanentsHost, state: &State, entry: &StackEntry) -> Result<u32, Error> {
    let (source, cause) = draw_cause(host, state, entry)?;
    let mut matching = host.events_after(state, cause).iter().filter_map(|row| match row.kind {
        EventKind::DieRolled { source: actual, stack, roller, sides: 20, result }
            if row.cause == Some(cause) && actual == source && stack == entry.id
                && roller == entry.object.controller && (1..=20).contains(&result) => Some(u32::from(result)),
        _ => None,
    });
    let amount = matching.next().ok_or_else(|| invalid_state("d20 draw lost its roll"))?;
    if matching.next().is_some() { return Err(invalid_state("d20 draw has duplicate rolls")); }
    Ok(amount)
}

pub fn start_draw(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let (source, cause) = draw_cause(host, state, entry)?;
    let roller = entry.object.controller;
    if !state.player(roller)?.in_game { return Ok(completed(false)); }
    let result = host.random_below(state, Some("combat-draw-d20"), 20).map_err(|e| effect_error(entry, e))? as u8 + 1;
    host.emit_caused(state, cause, EventKind::DieRolled { source, stack: entry.id, roller, sides: 20, result }).map_err(|e| effect_error(entry, e))?;
    host.start_draws(state, catalog, entry, roller, u32::from(result))
}

pub fn execute(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, result: D20TokenResult) -> Result<EffectProgress, Error> {
    let invalid = || invalid_state("d20 token trigger lost its committed occurrence");
    let source = entry.object.source.ok_or_else(invalid)?;
    if entry.object.kind != StackKind::TriggeredAbility { return Err(invalid()); }
    let occurrence = host.original_trigger_cause(state, entry)?;
    let cause = host.event_at(state, occurrence).ok_or_else(invalid)?;
    let valid = match (result, &cause.kind) {
        (D20TokenResult::FaceValue, EventKind::Damage { source: ds, target: DamageTarget::Player(_), combat: true, dealt, .. }) =>
            ds.object == Some(source) && *dealt > 0 && (entry.is_copy || matches!(entry.trigger_context, TriggerContext::Damage { event } if event == occurrence)),
        (D20TokenResult::ThreeBands, EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. })) => {
            if entry.is_copy { attackers.iter().any(|a| a.attacker == source) }
            else { matches!(entry.trigger_context, TriggerContext::Attack { declaration, member, attacker, .. }
                if declaration == occurrence && attacker == source && attackers.get(member as usize).is_some_and(|a| a.attacker == source)) }
        }
        _ => false,
    };
    if !valid { return Err(invalid()); }
    let roller = entry.object.controller;
    if !state.player(roller)?.in_game { return Ok(completed(false)); }
    let face = host.random_below(state, Some(STREAM), 20).map_err(|e| effect_error(entry, e))? as u8 + 1;
    let roll = host.emit_caused(state, super::cause(entry).unwrap_or(occurrence), EventKind::DieRolled { source, stack: entry.id, roller, sides: 20, result: face }).map_err(|e| effect_error(entry, e))?;
    let Some(EventKind::DieRolled { result: face, .. }) = host.event_at(state, roll).map(|e| &e.kind) else { return Err(invalid()); };
    let count = result.quantity(u32::from(*face));
    host.committed_tokens_publish(state, catalog, roll).map_err(|e| effect_error(entry, e))?;
    tokens::create_with_flags(host, state, catalog, entry, token, roller, count, false, false, None, false)?;
    Ok(completed(true))
}
