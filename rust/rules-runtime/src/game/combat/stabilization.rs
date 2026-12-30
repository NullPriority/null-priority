//! Keep live combat relationships synchronized with the authoritative objects.

use super::{AttackRecipient, CombatError, aims};
use crate::game::artifacts::Catalog;
use crate::game::layers::effective_creature;
use crate::game::state::{ObjectRef, SeatId, State};
use std::collections::BTreeSet;

fn reconcile_combatants(catalog: &Catalog, state: &mut State) -> Result<bool, CombatError> {
    let mut kept_attackers = BTreeSet::new();
    let mut kept_blockers = BTreeSet::new();
    let mut removed_recipients = BTreeSet::new();
    if let Some(active) = state.combat.attacking_player {
        for attack in &state.combat.attacks {
            let assignment = attack.assignment;
            if !live_combatant(catalog, state, assignment.attacker, active)? {
                continue;
            }
            match assignment.recipient() {
                AttackRecipient::Player(defender) => {
                    if !state.player(defender).is_ok_and(|player| player.in_game) {
                        continue;
                    }
                }
                AttackRecipient::Object(aim) => {
                    if !attack.recipient_removed
                        && !aims::object_aim_is_current(state, catalog, aim)?
                    {
                        removed_recipients.insert(assignment.attacker);
                    }
                }
            }
            kept_attackers.insert(assignment.attacker);
        }
    }
    for block in &state.combat.blocks {
        if live_combatant(catalog, state, block.assignment.blocker, block.controller)? {
            kept_blockers.insert(block.assignment.blocker);
        }
    }
    let changed = kept_attackers.len() != state.combat.attacks.len()
        || kept_blockers.len() != state.combat.blocks.len()
        || !removed_recipients.is_empty();
    if changed {
        state.combat.attacks.retain_mut(|attack| {
            attack.recipient_removed |= removed_recipients.contains(&attack.assignment.attacker);
            kept_attackers.contains(&attack.assignment.attacker)
        });
        state
            .combat
            .blocks
            .retain(|block| kept_blockers.contains(&block.assignment.blocker));
    }
    Ok(changed)
}

pub(super) fn live_combatant(
    catalog: &Catalog,
    state: &State,
    object: ObjectRef,
    controller: SeatId,
) -> Result<bool, CombatError> {
    Ok(state.player(controller).is_ok_and(|player| player.in_game)
        && state
            .object(object)
            .is_ok_and(|card| card.controller == controller)
        && effective_creature(state, catalog, object)?.is_some())
}

pub fn reconcile_after_departure(catalog: &Catalog, state: &mut State) -> Result<(), CombatError> {
    reconcile_combatants(catalog, state).map(|_| ())
}
