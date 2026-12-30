//! Keep live combat relationships synchronized with the authoritative objects.

use super::{
    Attack, AttackAssignment, AttackRecipient, BlockAssignment, CombatError, aims, invalid_state,
};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, effective_creature};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn player_in_game(state: &State, seat: SeatId) -> bool {
    state.player(seat).is_ok_and(|player| player.in_game)
}

/// Whether `object` currently exists as an unphased permanent on the battlefield.
pub(super) fn is_live_battlefield_permanent(state: &State, object: ObjectRef) -> bool {
    state
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
}

/// Whether `attacker` is an unphased battlefield permanent currently controlled
/// by the active in-game attacking player.
pub(super) fn is_live_attacker_card(state: &State, attacker: ObjectRef) -> bool {
    state.object(attacker).is_ok_and(|card| {
        card.zone == Zone::Battlefield
            && !card.phased_out
            && state.combat.attacking_player == Some(card.controller)
            && player_in_game(state, card.controller)
    })
}

/// Return current layer characteristics when `object` is a live unphased
/// battlefield creature (optionally restricted to `controller`).
pub(super) fn live_battlefield_creature(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
    controller: Option<SeatId>,
) -> Result<Option<CharacteristicFacts>, CombatError> {
    if !is_live_battlefield_permanent(read.state(), object) {
        return Ok(None);
    }
    Ok(read.current(object)?.filter(|facts| {
        facts.has_type(CardType::Creature)
            && controller.is_none_or(|seat| facts.controller == seat)
    }))
}

/// Shared validity check for a live or restored attack aim.
pub(super) fn attack_aim_valid(
    state: &State,
    catalog: &Catalog,
    recipient: AttackRecipient,
    recipient_removed: bool,
) -> Result<bool, CombatError> {
    match recipient {
        AttackRecipient::Player(defender) => Ok(!recipient_removed && player_in_game(state, defender)),
        AttackRecipient::Object(aim) => {
            Ok(recipient_removed || aims::object_aim_is_current(state, catalog, aim)?)
        }
    }
}

fn should_retain_attack(
    catalog: &Catalog,
    state: &State,
    attack: &Attack,
    active: SeatId,
) -> Result<(bool, bool), CombatError> {
    let assignment = attack.assignment;
    if !live_combatant(catalog, state, assignment.attacker, active)? {
        return Ok((false, false));
    }
    match assignment.recipient() {
        AttackRecipient::Player(defender) => {
            if !player_in_game(state, defender) {
                return Ok((false, false));
            }
            Ok((true, false))
        }
        AttackRecipient::Object(aim) => {
            let mark_removed = !attack.recipient_removed
                && !aims::object_aim_is_current(state, catalog, aim)?;
            Ok((true, mark_removed))
        }
    }
}

fn reconcile_combatants(catalog: &Catalog, state: &mut State) -> Result<bool, CombatError> {
    let mut kept_attackers = BTreeSet::new();
    let mut kept_blockers = BTreeSet::new();
    let mut removed_recipients = BTreeSet::new();
    if let Some(active) = state.combat.attacking_player {
        for attack in &state.combat.attacks {
            let (keep, mark_removed) = should_retain_attack(catalog, state, attack, active)?;
            if !keep {
                continue;
            }
            if mark_removed {
                removed_recipients.insert(attack.assignment.attacker);
            }
            kept_attackers.insert(attack.assignment.attacker);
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

/// Validate all live attacking and blocking relationships on checkpoint restore.
pub(super) fn validate_restored_combatants(
    catalog: &Catalog,
    state: &State,
    active: SeatId,
) -> Result<(), CombatError> {
    let combat = &state.combat;
    let mut attacks = BTreeMap::new();
    for attack in &combat.attacks {
        let AttackAssignment {
            attacker, defender, ..
        } = attack.assignment;
        let aim_valid =
            attack_aim_valid(state, catalog, attack.assignment.recipient(), attack.recipient_removed)?;
        if defender == active
            || !aim_valid
            || !live_combatant(catalog, state, attacker, active)?
            || attacks
                .insert(attacker, (defender, attack.was_blocked))
                .is_some()
        {
            return Err(invalid_state("Invalid restored attacker or defender"));
        }
    }
    let mut blocks = BTreeSet::new();
    for block in &combat.blocks {
        let BlockAssignment { blocker, attacker } = block.assignment;
        if block.controller == active
            || !combat.blockers_declared.contains(&block.controller)
            || !live_combatant(catalog, state, blocker, block.controller)?
            || !blocks.insert(blocker)
            || attacks
                .get(&attacker)
                .is_some_and(|(defender, blocked)| *defender != block.controller || !blocked)
        {
            return Err(invalid_state("Invalid restored blocker or counterpart"));
        }
    }
    Ok(())
}

pub(super) fn live_combatant(
    catalog: &Catalog,
    state: &State,
    object: ObjectRef,
    controller: SeatId,
) -> Result<bool, CombatError> {
    Ok(player_in_game(state, controller)
        && is_live_battlefield_permanent(state, object)
        && state
            .object(object)
            .is_ok_and(|card| card.controller == controller)
        && effective_creature(state, catalog, object)?.is_some())
}

pub fn reconcile_after_departure(catalog: &Catalog, state: &mut State) -> Result<(), CombatError> {
    reconcile_combatants(catalog, state).map(|_| ())
}
