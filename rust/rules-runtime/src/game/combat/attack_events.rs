//! Declaration facts and exact live attack-recipient reads for triggered effects.

use super::rule_modes::{BlockCounterpartFacts, TokenAttackHistory, UnblockedAttackerPublication};
use super::{
    AttackAssignment, AttackRecipient, BlockAssignment, CombatError, CombatEvent, invalid_state,
};
use crate::game::artifacts::quantity::EffectiveStat;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{self, EventId, EventKind, QuantityDemand};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, current_characteristics};
use crate::game::state::{CommanderDesignationId, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

/// The original designated owner is independent of the attacker controller.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredCommander {
    pub designation: CommanderDesignationId,
    pub owner: SeatId,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredAttack {
    pub facts: CharacteristicFacts,
    pub recipient: AttackRecipient,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander: Option<DeclaredCommander>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub token: Option<bool>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub equipment: Vec<crate::game::attachments::AttachedCombatObserver>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackDeclaration {
    pub active: SeatId,
    pub members: Vec<DeclaredAttack>,
}

/// One announced attacker/blocker pair, sealed before the step's priority.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredBlockPair {
    pub attacker: ObjectRef,
    pub blocker: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attacker_facts: Option<CharacteristicFacts>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub blocker_facts: Option<CharacteristicFacts>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub equipment: Vec<crate::game::attachments::AttachedCombatObserver>,
}

pub(super) fn publish(
    catalog: &Catalog,
    state: &mut State,
    active: SeatId,
    assignments: Vec<AttackAssignment>,
) -> Result<(), CombatError> {
    let members =
        assignments
            .iter()
            .map(|assignment| {
                let facts = current_characteristics(state, catalog, assignment.attacker)?
                    .filter(|facts| {
                        facts.zone == Zone::Battlefield
                            && facts.controller == active
                            && facts.types.contains(&CardType::Creature)
                            && facts.power.is_some()
                    })
                    .ok_or_else(|| {
                        invalid_state("A declared attack lost its effective creature facts")
                    })?;
                let card = state.object(assignment.attacker)?;
                Ok(DeclaredAttack {
                    facts,
                    recipient: assignment.recipient(),
                    commander: state.combat.beginning.and_then(|_| card.commander).map(
                        |designation| DeclaredCommander {
                            designation,
                            owner: card.owner,
                        },
                    ),
                    token: (state.rules_profile().combat_modes().token_history == TokenAttackHistory::Exact)
                        .then_some(card.kind == crate::game::state::ObjectKind::Token),
                    equipment: Vec::new(),
                })
            })
            .collect::<Result<Vec<_>, CombatError>>()?;
    let declaration = events::publish_attack_declaration(
        state,
        catalog,
        AttackDeclaration { active, members },
        assignments,
    )?;
    state.combat.declaration = Some(declaration);
    Ok(())
}

/// Actual player-directed choices in the declared attacking cohort. This
/// history remains independent of future removals, object aims, and enters-attacking.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DeclaredPlayerAttack {
    pub attacker: ObjectRef,
    pub defender: SeatId,
}

pub fn last_declared_attacks(state: &State) -> Option<&[AttackAssignment]> {
    if !state.combat.attackers_declared {
        return None;
    }
    if !state.combat.had_attackers {
        return Some(&[]);
    }
    // Old native checkpoints omit declaration ID when no extended attack
    // facts were written. The latest unended declaration has the same original rows.
    let event = if let Some(id) = state.combat.declaration {
        events::event_at(state, id)?
    } else {
        let latest = events::journal(state).iter().rev().find(|event| matches!(
            event.kind,
            EventKind::Combat(CombatEvent::AttackersDeclared { .. } | CombatEvent::Ended { .. })
        ));
        if state.combat.beginning.is_some_and(|beginning| latest.is_none_or(|event| event.id < beginning)) {
            return Some(&[]);
        }
        latest?
    };
    match &event.kind {
        EventKind::Combat(CombatEvent::AttackersDeclared {
            player, attackers, ..
        }) if Some(*player) == state.combat.attacking_player => Some(attackers),
        _ => None,
    }
}

pub fn declared_player_attacks(state: &State) -> Option<Vec<DeclaredPlayerAttack>> {
    Some(
        last_declared_attacks(state)?
            .iter()
            .filter_map(|row| {
                row.permanent.is_none().then_some(DeclaredPlayerAttack {
                    attacker: row.attacker,
                    defender: row.defender,
                })
            })
            .collect(),
    )
}

/// Distinct seats actually selected as player recipients in this cohort.
/// Protected permanent aims do not count as declaring an attack on a player.
pub fn declared_attacked_players(state: &State) -> Option<std::collections::BTreeSet<SeatId>> {
    Some(declared_player_attacks(state)?.into_iter().map(|row| row.defender).collect())
}

/// Current-turn declared token history. Entries already attacking do not
/// count. None is an explicit unavailable historical fact, never false.
pub fn token_attack_performed(state: &State, actor: SeatId) -> Option<bool> {
    if state.rules_profile().combat_modes().token_history != TokenAttackHistory::Exact {
        return None;
    }
    let mut found = false;
    let mut complete = true;
    for event in events::journal(state).iter().rev() {
        match &event.kind {
            EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan { number, .. })
                if *number == state.turn_sequence() => return complete.then_some(found),
            EventKind::Combat(CombatEvent::AttackersDeclared { player, declaration, .. })
                if *player == actor =>
            {
                if let Some(declaration) = declaration {
                    for row in &declaration.members {
                        if let Some(token) = row.token {
                            found |= token;
                        } else {
                            complete = false;
                        }
                    }
                } else {
                    complete = false;
                }
            }
            _ => {}
        }
    }
    None
}

/// Exact living attacking objects, including actual entries as attackers
/// and members whose original attacked permanent has left combat.
pub fn current_attackers(state: &State) -> impl Iterator<Item = ObjectRef> + '_ {
    state.combat.attacks().filter_map(|assignment| {
        let card = state.object(assignment.attacker).ok()?;
        (card.zone == Zone::Battlefield
            && !card.phased_out
            && state.combat.attacking_player == Some(card.controller)
            && state
                .player(card.controller)
                .is_ok_and(|player| player.in_game))
        .then_some(assignment.attacker)
    })
}

/// The immutable current combat epoch. Established native snapshots can derive
/// it from their already committed BeginningCombat occurrence.
pub fn beginning_combat_receipt(state: &State) -> Option<EventId> {
    let player = state.combat.attacking_player?;
    state.combat.beginning.or_else(|| events::journal(state).iter().rev().find(|event| matches!(
        event.kind,
        EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StepBegan {
            active, step: crate::game::scheduler::Step::BeginningCombat,
        }) if active == player
    )).map(|event| event.id))
}

/// A selected exact unblocked attacker can be retained through its paid return
/// as long as Actions binds the same type to that actual payment and stack item.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NinjutsuReturnCandidate {
    pub attacker: ObjectRef,
    pub payer: SeatId,
    pub combat: EventId,
    pub recipient: AttackRecipient,
}

pub fn ninjutsu_return_candidates(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<NinjutsuReturnCandidate>, CombatError> {
    use crate::game::scheduler::{Step, turn};

    let combat = &state.combat;
    if combat.attacking_player != Some(actor) || !combat.attackers_declared
        || !matches!(turn(state).step, Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat)
        || super::defenders(state).iter().any(|seat| !combat.blockers_declared.contains(seat))
    {
        return Ok(Vec::new());
    }
    let epoch = beginning_combat_receipt(state)
        .ok_or_else(|| invalid_state("Unblocked attacker candidates lack their actual combat epoch"))?;
    let read = CharacteristicRead::new(state, catalog);
    let mut candidates = Vec::new();
    for attack in combat.attacks.iter().filter(|attack| !attack.was_blocked) {
        let attacker = attack.assignment.attacker;
        if read.current(attacker)?.is_some_and(|facts| {
            facts.zone == Zone::Battlefield && facts.controller == actor && facts.has_type(CardType::Creature)
        }) {
            candidates.push(NinjutsuReturnCandidate {
                attacker,
                payer: actor,
                combat: epoch,
                recipient: attack.assignment.recipient(),
            });
        }
    }
    Ok(candidates)
}

pub fn declaration_id(state: &State) -> Option<EventId> {
    state.combat.declaration
}

/// The first exact occurrence authority when a combat has entrants but
/// did not declare attackers. Not a substitute for a declared attack trigger.
pub fn attack_scope_receipt(state: &State) -> Option<EventId> {
    state.combat.declaration.or_else(|| {
        state.combat.had_attacking_creature().then(|| beginning_combat_receipt(state)).flatten()
    })
}

pub fn attack_recipient(state: &State, attacker: ObjectRef) -> Option<AttackRecipient> {
    let card = state.object(attacker).ok()?;
    if card.zone != Zone::Battlefield
        || card.phased_out
        || Some(card.controller) != state.combat.attacking_player
        || !state.player(card.controller).ok()?.in_game
    {
        return None;
    }
    let attack = state
        .combat
        .attacks
        .iter()
        .find(|row| row.assignment.attacker == attacker)?;
    if attack.recipient_removed || !state.player(attack.assignment.defender).ok()?.in_game {
        return None;
    }
    let recipient = attack.assignment.recipient();
    if let AttackRecipient::Object(aim) = recipient {
        let card = state.object(aim.permanent.object).ok()?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return None;
        }
    }
    Some(recipient)
}

pub fn attack_recipient_for_declaration(
    state: &State,
    declaration: EventId,
    attacker: ObjectRef,
) -> Result<Option<AttackRecipient>, CombatError> {
    if state.combat.declaration != Some(declaration) {
        return Ok(None);
    }
    state.object(attacker)?;
    Ok(attack_recipient(state, attacker))
}

/// Exact present pairs from the finalized blocking cohort. Earlier detached
/// blockers keep their graph status, but have no current counterpart.
pub fn finalized_block_pairs(
    state: &State,
    declaration: EventId,
) -> Result<Vec<BlockAssignment>, CombatError> {
    let combat = &state.combat;
    if !combat.attackers_declared
        || attack_scope_receipt(state) != Some(declaration)
        || combat.blocking.is_some()
        || crate::game::scheduler::turn(state).step != crate::game::scheduler::Step::DeclareBlockers
        || super::defenders(state)
            .iter()
            .any(|seat| !combat.blockers_declared.contains(seat))
    {
        return Err(invalid_state(
            "Blocking pairs require their complete current declaration",
        ));
    }
    let mut pairs: Vec<_> = combat
        .effective_blocks()
        .into_iter()
        .filter(|block| combat.is_attacking(block.attacker))
        .collect();
    pairs.sort_by_key(|block| (block.attacker, block.blocker));
    Ok(pairs)
}

/// Complete one blocking step. Distinct pairs remain distinct observers even
/// when several creatures blocked the same attacker.
pub fn publish_blocking_outcome(catalog: &Catalog, state: &mut State) -> Result<(), CombatError> {
    if state.rules_profile().combat_modes().block_counterparts == BlockCounterpartFacts::Sealed
        && let Some(declaration) = attack_scope_receipt(state)
    {
        let pairs = {
            let read = CharacteristicRead::new(state, catalog);
            finalized_block_pairs(state, declaration)?
                .into_iter()
                .map(|pair| {
                    let attacker = read.current(pair.attacker)?.ok_or_else(|| {
                        invalid_state("A blocking pair lost its exact attacker facts")
                    })?;
                    let blocker = read.current(pair.blocker)?.ok_or_else(|| {
                        invalid_state("A blocking pair lost its exact blocker facts")
                    })?;
                    Ok(DeclaredBlockPair {
                        attacker: pair.attacker,
                        blocker: pair.blocker,
                        attacker_facts: Some(attacker),
                        blocker_facts: Some(blocker),
                        equipment: Vec::new(),
                    })
                })
                .collect::<Result<Vec<_>, CombatError>>()?
        };
        let event = events::publish_blocking_pairs(state, catalog, declaration, pairs)?;
        state.combat.blocking = Some(event);
    }
    publish_unblocked_attackers(state)
}

pub(super) fn validate_blocking(state: &State, catalog: &Catalog) -> Result<(), CombatError> {
    let combat = &state.combat;
    if state.rules_profile().combat_modes().block_counterparts == BlockCounterpartFacts::Disabled {
        let _ = catalog;
        return if combat.blocking.is_none() {
            Ok(())
        } else {
            Err(invalid_state(
                "Blocking pair receipts require their admitted profile",
            ))
        };
    }
    let Some(declaration) = attack_scope_receipt(state) else {
        return if combat.blocking.is_none() {
            Ok(())
        } else {
            Err(invalid_state(
                "Blocking pairs lack their attack declaration",
            ))
        };
    };
    let events = events::events_after(state, declaration);
    let announced: Vec<_> = events
        .iter()
        .filter_map(|event| match &event.kind {
            EventKind::Combat(CombatEvent::BlockersDeclared { blockers, .. }) => Some(blockers),
            _ => None,
        })
        .flatten()
        .copied()
        .collect();
    let declared_bands = events.iter().find_map(|event| match &event.kind {
        EventKind::Combat(CombatEvent::AttackBandsDeclared { bands, .. }) => Some(bands.as_slice()),
        _ => None,
    }).unwrap_or_default();
    let known_attackers = declared_bands.iter().flat_map(|band| band.members.iter().copied())
        .chain(announced.iter().map(|pair| pair.attacker)).collect();
    let announced: std::collections::BTreeSet<_> =
        super::declaration_rules::bands::expand_block_edges(&announced, declared_bands, &known_attackers)
            .into_iter().map(|block| (block.attacker, block.blocker)).collect();
    let mut recorded = events.iter().filter(|event| {
        matches!(
            event.kind,
            EventKind::Combat(CombatEvent::BlockingPairs { .. })
        )
    });
    let receipt = recorded.next();
    if receipt.map(|row| row.id) != combat.blocking || recorded.next().is_some() {
        return Err(invalid_state(
            "Blocking pair receipt differs from actual history",
        ));
    }
    if let Some(event) = receipt {
        let EventKind::Combat(CombatEvent::BlockingPairs {
            declaration: declared,
            pairs,
        }) = &event.kind
        else {
            return Err(invalid_state(
                "Blocking pair receipt has the wrong event type",
            ));
        };
        let sealed: Vec<_> = pairs
            .iter()
            .map(|pair| (pair.attacker, pair.blocker))
            .collect();
        if event.cause != Some(declaration)
            || *declared != declaration
            || sealed.windows(2).any(|pair| pair[0] >= pair[1])
            || sealed.iter().any(|pair| !announced.contains(pair))
            || pairs.iter().any(|pair| {
                !pair
                    .attacker_facts
                    .as_ref()
                    .is_some_and(|facts| facts.reference == pair.attacker)
                    || !pair
                        .blocker_facts
                        .as_ref()
                        .is_some_and(|facts| facts.reference == pair.blocker)
            })
        {
            return Err(invalid_state(
                "Blocking pair receipt differs from announced pairs",
            ));
        }
    }
    Ok(())
}

/// Commit the unblocked members after all defending pilots have acted.
/// A previously blocked attacker remains blocked if its blockers depart.
pub fn publish_unblocked_attackers(state: &mut State) -> Result<(), CombatError> {
    let combat = &state.combat;
    if combat.beginning.is_none()
        || state.rules_profile().combat_modes().unblocked != UnblockedAttackerPublication::Cohort
    {
        return Ok(());
    }
    if crate::game::scheduler::turn(state).step != crate::game::scheduler::Step::DeclareBlockers
        || !combat.attackers_declared
        || combat.unblocked.is_some()
        || super::defenders(state)
            .iter()
            .any(|seat| !combat.blockers_declared.contains(seat))
    {
        return Err(invalid_state(
            "Unblocked combatants need their complete current blocking cohort",
        ));
    }
    let attackers: Vec<_> = combat
        .attacks
        .iter()
        .filter(|row| !row.was_blocked)
        .map(|row| row.assignment.attacker)
        .collect();
    if attackers.is_empty() {
        return Ok(());
    }
    let declaration = attack_scope_receipt(state)
        .ok_or_else(|| invalid_state("Unblocked combatants lack their combat occurrence"))?;
    let event = events::emit_caused(
        state,
        declaration,
        EventKind::Combat(CombatEvent::AttackersUnblocked {
            declaration,
            attackers,
        }),
    )?;
    state.combat.unblocked = Some(event);
    Ok(())
}

pub(super) fn validate_unblocked(state: &State) -> Result<(), CombatError> {
    if let Some(declaration) = attack_scope_receipt(state)
        && state.combat.beginning.is_some()
    {
        let mut observed = events::events_after(state, declaration)
            .iter()
            .filter(|row| {
                matches!(
                    row.kind,
                    EventKind::Combat(CombatEvent::AttackersUnblocked { .. })
                )
            });
        if observed.next().map(|row| row.id) != state.combat.unblocked || observed.next().is_some()
        {
            return Err(invalid_state(
                "Unblocked combat receipt differs from its committed history",
            ));
        }
    }
    let Some(event) = state.combat.unblocked else {
        return Ok(());
    };
    let receipt = events::event_at(state, event)
        .ok_or_else(|| invalid_state("Unblocked combat receipt is missing"))?;
    let EventKind::Combat(CombatEvent::AttackersUnblocked {
        declaration,
        attackers,
    }) = &receipt.kind
    else {
        return Err(invalid_state(
            "Unblocked combat receipt has the wrong event kind",
        ));
    };
    let mut participants = std::collections::BTreeSet::new();
    let anchor = events::event_at(state, *declaration)
        .ok_or_else(|| invalid_state("Unblocked cohort lacks its combat occurrence"))?;
    if let EventKind::Combat(CombatEvent::AttackersDeclared { attackers: original, .. }) = &anchor.kind {
        participants.extend(original.iter().map(|row| row.attacker));
    }
    if let Some(beginning) = state.combat.beginning {
        for row in events::events_after(state, beginning).iter().take_while(|row| row.id < event) {
            if let EventKind::Combat(CombatEvent::EnteredAttacking { assignment, .. }) = &row.kind {
                participants.insert(assignment.attacker);
            }
        }
    }
    if state.combat.beginning.is_none()
        || attack_scope_receipt(state) != Some(*declaration)
        || receipt.cause != Some(*declaration)
        || attackers.is_empty()
        || attackers.windows(2).any(|pair| pair[0] >= pair[1])
        || attackers.iter().any(|attacker| !participants.contains(attacker))
    {
        return Err(invalid_state("Unblocked combat receipt does not match its declaration or actual entrants"));
    }
    Ok(())
}

pub(super) fn validate_declared_entries(state: &State) -> Result<(), CombatError> {
    let combat = &state.combat;
    for attack in combat.attacks.iter().filter(|row| row.entry_receipt.is_some()) {
        let Some(id) = attack.entry_receipt else { continue };
        let receipt = events::event_at(state, id)
            .ok_or_else(|| invalid_state("Entering attack receipt is absent"))?;
        let EventKind::Combat(CombatEvent::EnteredAttacking { assignment, arrival, .. }) = &receipt.kind else {
            return Err(invalid_state("Entering attack receipt has a different occurrence"));
        };
        if *assignment != attack.assignment || receipt.cause != Some(*arrival)
            || combat.beginning.is_none_or(|beginning| *arrival <= beginning)
            || !matches!(
                events::event_at(state, *arrival).map(|event| &event.kind),
                Some(EventKind::ZoneChanged { to: Some(object), destination: Zone::Battlefield, .. })
                    if *object == assignment.attacker
            )
        {
            return Err(invalid_state("Entering attack receipt differs from its exact current member"));
        }
    }
    Ok(())
}

/// A restored live declaration belongs to its one journaled combat epoch.
pub(super) fn validate_declaration(state: &State) -> Result<(), CombatError> {
    let combat = &state.combat;
    if combat.declaration.is_none()
        && combat.attacks.iter().all(|row| row.entry_receipt.is_some())
        && (!combat.had_attackers || combat.beginning.is_some_and(|beginning| {
            events::events_after(state, beginning).iter().any(|event| {
                matches!(event.kind, EventKind::Combat(CombatEvent::EnteredAttacking { .. }))
            })
        }))
    {
        return Ok(());
    }
    if !combat.had_attackers {
        return if combat.declaration.is_none() {
            Ok(())
        } else {
            Err(invalid_state(
                "An empty declaration has a recorded attacker event",
            ))
        };
    }

    let latest = events::journal(state).iter().rev().find(|event| {
        matches!(
            event.kind,
            EventKind::Combat(CombatEvent::AttackersDeclared { .. } | CombatEvent::Ended { .. })
        )
    });
    if let Some(event) = latest
        && let EventKind::Combat(CombatEvent::AttackersDeclared {
            player,
            attackers,
            declaration,
        }) = &event.kind
        && Some(*player) == combat.attacking_player
        && declaration.as_ref().map(|_| event.id) == combat.declaration
        && combat.attacks.iter().filter(|row| row.entry_receipt.is_none())
            .all(|live| attackers.contains(&live.assignment))
    {
        return Ok(());
    }
    Err(invalid_state(
        "Restored combat does not reproduce its declaration event",
    ))
}

/// Additional ordinary target protections remain with Actions. This checks
/// Mentor's relation against the independently verified discovery.
pub fn mentor_eligible_target(
    catalog: &Catalog,
    state: &State,
    declaration: EventId,
    source: ObjectRef,
    target: ObjectRef,
) -> Result<bool, CombatError> {
    if source == target
        || state.combat.declaration != Some(declaration)
        || !state.combat.attacks().any(|row| row.attacker == target)
    {
        return Ok(false);
    }
    let event = events::event_at(state, declaration)
        .ok_or_else(|| invalid_state("Mentor lost its original declaration"))?;
    let EventKind::Combat(super::CombatEvent::AttackersDeclared {
        declaration: Some(snapshot),
        ..
    }) = &event.kind
    else {
        return Err(invalid_state("Mentor cause is not an attack declaration"));
    };
    let member = snapshot
        .members
        .iter()
        .find(|member| member.facts.reference == source)
        .ok_or_else(|| invalid_state("Mentor source did not declare this attack"))?;
    if member.facts.power.is_none() {
        return Err(invalid_state(
            "Mentor declaration lacks the exact source power",
        ));
    }

    let read = CharacteristicRead::new(state, catalog);
    let Some(target_power) = creature_power(&read, target)? else {
        return Ok(false);
    };
    let source_power = match state.object(source) {
        Ok(card) if card.zone == Zone::Battlefield => creature_power(&read, source)?,
        _ => {
            let demand = QuantityDemand::SourceStat(EffectiveStat::Power);
            events::departure(state, source)
                .filter(|receipt| {
                    receipt.event > declaration && receipt.before.origin == Zone::Battlefield
                })
                .and_then(|receipt| receipt.quantity(&demand))
                .ok_or_else(|| invalid_state("Mentor lacks its exact departed power"))?
                .value
        }
    };
    Ok(source_power.is_some_and(|power| target_power < power))
}

fn creature_power(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
) -> Result<Option<i32>, CombatError> {
    Ok(read
        .current(object)?
        .filter(|facts| facts.zone == Zone::Battlefield && facts.has_type(CardType::Creature))
        .and_then(|facts| facts.power))
}
