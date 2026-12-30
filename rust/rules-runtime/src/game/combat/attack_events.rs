//! Declaration facts and exact live attack-recipient reads for triggered effects.

use super::{AttackAssignment, CombatError, CombatEvent, event_error, invalid_state};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{self, EventId, EventKind};
use crate::game::layers::{CharacteristicFacts, current_characteristics};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "value")]
pub enum AttackRecipient {
    Player(SeatId),
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredAttack {
    pub facts: CharacteristicFacts,
    pub recipient: AttackRecipient,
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
    let members = assignments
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
            Ok(DeclaredAttack {
                facts,
                recipient: AttackRecipient::Player(assignment.defender),
            })
        })
        .collect::<Result<Vec<_>, CombatError>>()?;
    let declaration = events::publish_attack_declaration(
        state,
        catalog,
        AttackDeclaration { active, members },
        assignments,
    )
    .map_err(event_error)?;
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
    state.object(attacker).map_err(super::state_error)?;
    Ok(attack_recipient(state, attacker))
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
        && combat.attacks().all(|live| {
            attackers
                .iter()
                .any(|original| original.attacker == live.attacker)
        })
    {
        return Ok(());
    }
    Err(invalid_state(
        "Restored combat does not reproduce its declaration event",
    ))
}
