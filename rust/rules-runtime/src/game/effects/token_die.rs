//! Resolved d20 results share the normal replacement-aware token creation path.
use super::{EffectProgress, completed, effect_error, invalid_state, tokens};
use crate::game::artifacts::token_die::D20TokenResult;
use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardId, CardType, Catalog, Operation, TargetGroup, TargetRequirement, TriggerEvent};
use crate::game::combat::CombatEvent;
use crate::game::events::{self, Cardinality, DamageTarget, EventKind, SelfCombatDamageRecipient,
    SourceRoster, Subscription, Timing, TriggerContext};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::State;
use crate::game::wire::Error;

const STREAM: &str = "combat-token-d20";

#[allow(clippy::too_many_arguments)]
pub(super) fn admits(
    catalog: &Catalog, ability: &AbilityDefinition, targets: &[TargetRequirement],
    instructions: &[Operation], groups: &[TargetGroup], operation: &Operation, token: &str,
    result: D20TokenResult,
) -> bool {
    let trigger_matches = match result {
        D20TokenResult::FaceValue => matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, opponents_only: false },
                cardinality: Cardinality::EachMember,
                limit: None, intervening: None,
            })
        }),
        D20TokenResult::ThreeBands => matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }),
    };
    catalog.schema_version() == 6 && !ability.has_mode_shape() && ability.costs.is_none()
        && targets.is_empty() && groups.is_empty() && trigger_matches
        && instructions == std::slice::from_ref(operation)
        && catalog.token_at_instruction_root(token, &ability.id, 0).is_some_and(|definition|
            result != D20TokenResult::ThreeBands
                || (definition.card_types == [CardType::Artifact] && definition.subtypes == ["treasure"]))
}

pub(super) fn admits_self_combat_draw(ability:&AbilityDefinition) -> bool {
    matches!(&ability.kind, AbilityKind::Triggered {
        event:TriggerEvent::Subscription(Subscription {
            source:SourceRoster::Battlefield,
            timing:Timing::SelfCombatDamage {recipient:SelfCombatDamageRecipient::Player,opponents_only:false},
            cardinality:Cardinality::EachMember,limit:None,intervening:None,
        }),
    })
}

fn draw_cause(state:&State,entry:&StackEntry) -> Result<(crate::game::state::ObjectRef,events::EventId),Error> {
    let invalid = ||invalid_state("d20 draw lost its committed self hit");
    let source = entry.object.source.ok_or_else(invalid)?;
    let occurrence = crate::game::scheduler::placement::original_trigger_cause(state,entry)?;
    if entry.object.kind != StackKind::TriggeredAbility || (!entry.is_copy
        && !matches!(entry.trigger_context,TriggerContext::Damage {event} if event==occurrence))
        || !events::event_at(state,occurrence).is_some_and(|row|matches!(&row.kind,EventKind::Damage {
            source:actual,target:DamageTarget::Player(_),combat:true,dealt,..
        } if actual.object==Some(source) && *dealt>0))
    { return Err(invalid()); }
    Ok((source,super::cause(entry).unwrap_or(occurrence)))
}

pub(super) fn draw_count(state:&State,entry:&StackEntry) -> Result<u32,Error> {
    let (source,cause) = draw_cause(state,entry)?;
    let mut matching = events::events_after(state,cause).iter().filter_map(|row| match row.kind {
        EventKind::DieRolled {source:actual,stack,roller,sides:20,result}
            if row.cause==Some(cause) && actual==source && stack==entry.id
                && roller==entry.object.controller && (1..=20).contains(&result) => Some(u32::from(result)),
        _ => None,
    });
    let amount = matching.next().ok_or_else(||invalid_state("d20 draw lost its roll"))?;
    if matching.next().is_some() { return Err(invalid_state("d20 draw has duplicate rolls")); }
    Ok(amount)
}

pub(super) fn start_draw(state:&mut State,catalog:&Catalog,entry:&StackEntry) -> Result<EffectProgress,Error> {
    let (source,cause) = draw_cause(state,entry)?;
    let roller = entry.object.controller;
    if !state.player(roller)?.in_game { return Ok(completed(false)); }
    let result = state.random_below(Some("combat-draw-d20"),20).map_err(|error|effect_error(entry,error))? as u8+1;
    events::emit_caused(state,cause,EventKind::DieRolled {source,stack:entry.id,roller,sides:20,result})
        .map_err(|error|effect_error(entry,error))?;
    super::draws::start(state,catalog,entry,roller,u32::from(result))
}

pub(super) fn execute(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, result: D20TokenResult,
) -> Result<EffectProgress, Error> {
    let invalid = || invalid_state("d20 token trigger lost its committed occurrence");
    let source = entry.object.source.ok_or_else(invalid)?;
    if entry.object.kind != StackKind::TriggeredAbility {
        return Err(invalid());
    }
    let occurrence = crate::game::scheduler::placement::original_trigger_cause(state, entry)?;
    let cause = events::event_at(state, occurrence).ok_or_else(invalid)?;
    let valid = match (result, &cause.kind) {
        (D20TokenResult::FaceValue, EventKind::Damage {
            source: damage_source, target: DamageTarget::Player(_), combat: true, dealt, ..
        }) => damage_source.object == Some(source) && *dealt > 0
            && (entry.is_copy || matches!(entry.trigger_context,
                TriggerContext::Damage { event } if event == occurrence)),
        (D20TokenResult::ThreeBands, EventKind::Combat(CombatEvent::AttackersDeclared { attackers, .. })) => {
            if entry.is_copy {
                attackers.iter().any(|assignment| assignment.attacker == source)
            } else {
                matches!(entry.trigger_context, TriggerContext::Attack { declaration, member, attacker, .. }
                    if declaration == occurrence && attacker == source
                        && attackers.get(member as usize).is_some_and(|assignment| assignment.attacker == source))
            }
        }
        _ => false,
    };
    if !valid {
        return Err(invalid());
    }
    let roller = entry.object.controller;
    if !state.player(roller)?.in_game {
        return Ok(completed(false));
    }
    let face = state.random_below(Some(STREAM), 20).map_err(|error| effect_error(entry, error))? as u8 + 1;
    let roll = events::emit_caused(state, super::cause(entry).unwrap_or(occurrence), EventKind::DieRolled {
        source, stack: entry.id, roller, sides: 20, result: face,
    }).map_err(|error| effect_error(entry, error))?;
    let Some(EventKind::DieRolled { result: face, .. }) = events::event_at(state, roll).map(|event| &event.kind) else {
        return Err(invalid());
    };
    let count = result.quantity(u32::from(*face));
    events::committed_tokens::publish(state, catalog, roll).map_err(|error| effect_error(entry, error))?;
    tokens::create_with_flags(
        state, catalog, entry, token, roller, count, false, false, None, false,
    )?;
    Ok(completed(true))
}
