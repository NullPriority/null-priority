//! Declaration facts and exact live attack-recipient reads for triggered effects.

use super::{AttackAssignment, CombatError, CombatEvent, invalid_state};
use crate::game::artifacts::quantity::EffectiveStat;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{self, EventId, EventKind, QuantityDemand};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, current_characteristics};
use crate::game::state::{CommanderDesignationId, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "value")]
pub enum AttackRecipient {
    Player(SeatId),
}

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
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub equipment: Vec<crate::game::attachments::AttachedCombatObserver>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackDeclaration {
    pub active: SeatId,
    pub members: Vec<DeclaredAttack>,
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
                    recipient: AttackRecipient::Player(assignment.defender),
                    commander: state.combat.beginning.and_then(|_| card.commander).map(
                        |designation| DeclaredCommander {
                            designation,
                            owner: card.owner,
                        },
                    ),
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

pub fn declaration_id(state: &State) -> Option<EventId> {
    state.combat.declaration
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
    let assigned = state
        .combat
        .attacks()
        .find(|assignment| assignment.attacker == attacker)?;
    state
        .player(assigned.defender)
        .ok()?
        .in_game
        .then_some(AttackRecipient::Player(assigned.defender))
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

/// Commit the unblocked members after all defending pilots have acted.
/// A previously blocked attacker remains blocked if its blockers depart.
pub fn publish_unblocked_attackers(state: &mut State) -> Result<(), CombatError> {
    let combat = &state.combat;
    if combat.beginning.is_none() {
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
    let declaration = combat
        .declaration
        .ok_or_else(|| invalid_state("Unblocked combatants lack their declaration"))?;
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
    if let Some(declaration) = state.combat.declaration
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
    let Some(EventKind::Combat(CombatEvent::AttackersDeclared {
        attackers: original,
        ..
    })) = events::event_at(state, *declaration).map(|event| &event.kind)
    else {
        return Err(invalid_state(
            "Unblocked combat receipt lacks its original attackers",
        ));
    };
    if state.combat.beginning.is_none()
        || state.combat.declaration != Some(*declaration)
        || receipt.cause != Some(*declaration)
        || attackers.is_empty()
        || attackers.windows(2).any(|pair| pair[0] >= pair[1])
        || attackers
            .iter()
            .any(|attacker| !original.iter().any(|row| row.attacker == *attacker))
    {
        return Err(invalid_state(
            "Unblocked combat receipt does not match its declaration",
        ));
    }
    Ok(())
}

/// A restored live declaration belongs to its one journaled combat epoch.
pub(super) fn validate_declaration(state: &State) -> Result<(), CombatError> {
    let combat = &state.combat;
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
        && combat.attacks().all(|live| attackers.contains(&live))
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
