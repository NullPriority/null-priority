use super::{CombatError, event_error, invalid_selection, state_error};
use crate::game::artifacts::{Catalog, Keyword};
use crate::game::events::publish_zone_change;
use crate::game::layers::effective_creature;
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use crate::state_based::{CreatureStateBasedAction, creature_state_based_action};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CommanderZoneDecision {
    pub owner: SeatId,
    pub object: ObjectRef,
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Stabilization {
    pub changed: bool,
    pub defeated: Vec<SeatId>,
    pub decision: Option<CommanderZoneDecision>,
}

struct PermanentPass {
    deaths: Vec<ObjectRef>,
    deathtouch_checks: Vec<ObjectRef>,
    departed_tokens: Vec<ObjectRef>,
}

fn read_permanent_pass(catalog: &Catalog, state: &State) -> Result<PermanentPass, CombatError> {
    let mut plan = PermanentPass {
        deaths: Vec::new(),
        deathtouch_checks: Vec::new(),
        departed_tokens: Vec::new(),
    };
    let mut legends = BTreeSet::new();
    for card in state.cards() {
        let object = card.reference();
        if card.zone != Zone::Battlefield {
            if card.kind == ObjectKind::Token && card.zone != Zone::Outside {
                plan.departed_tokens.push(object);
            }
            continue;
        }
        if card.phased_out {
            continue;
        }
        let definition = catalog.card(&card.definition).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                "Missing battlefield card definition",
            )
        })?;
        if definition.legendary && !legends.insert((card.controller, definition.name.as_str())) {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Legend rule choices are outside the admitted native combat profile",
            ));
        }
        let Some(creature) = effective_creature(state, catalog, object)? else {
            continue;
        };
        let destroys = !creature.has_keyword(Keyword::Indestructible);
        match creature_state_based_action(
            i64::from(creature.toughness),
            i64::from(card.marked_damage),
            card.deathtouch_damage,
        ) {
            Some(CreatureStateBasedAction::PutIntoGraveyard) => plan.deaths.push(object),
            Some(CreatureStateBasedAction::Destroy) if destroys => plan.deaths.push(object),
            _ if card.deathtouch_damage => plan.deathtouch_checks.push(object),
            _ => {}
        }
    }
    Ok(plan)
}

pub fn stabilize(catalog: &Catalog, state: &mut State) -> Result<Stabilization, CombatError> {
    let config = state.config();
    let order = crate::game::scheduler::apnap_order(state);
    let mut defeated = Vec::new();
    for seat in &order {
        let player = state.player(*seat).map_err(state_error)?;
        if player.life <= 0
            || player.attempted_empty_draw
            || player.poison >= config.poison_to_lose
            || player
                .commander_damage
                .values()
                .any(|amount| *amount >= config.commander_damage_to_lose)
        {
            defeated.push(*seat);
        }
    }

    let plan = read_permanent_pass(catalog, state)?;
    let mut moves = Vec::with_capacity(plan.deaths.len());
    for original in plan.deaths {
        let destination = state
            .move_object(original, Zone::Graveyard, None)
            .map_err(state_error)?;
        moves.push((original, destination));
    }
    let mut changed =
        !moves.is_empty() || !plan.deathtouch_checks.is_empty() || !plan.departed_tokens.is_empty();
    for object in plan.deathtouch_checks {
        state.clear_deathtouch_damage(object).map_err(state_error)?;
    }
    for object in plan.departed_tokens {
        state
            .move_object(object, Zone::Outside, None)
            .map_err(state_error)?;
    }
    // Snapshot and apply the entire mandatory pass before any event discovers triggers.
    for (original, destination) in moves {
        publish_zone_change(state, catalog, original, Zone::Battlefield, destination)
            .map_err(event_error)?;
    }
    changed |= reconcile_combatants(catalog, state)?;
    let decision = if defeated.is_empty() && !changed {
        commander_decision(state, &order)
    } else {
        None
    };
    Ok(Stabilization {
        changed,
        defeated,
        decision,
    })
}

fn commander_decision(state: &State, order: &[SeatId]) -> Option<CommanderZoneDecision> {
    order.iter().find_map(|owner| {
        state
            .cards()
            .find(|card| {
                card.owner == *owner
                    && card.commander.is_some()
                    && card.commander_zone_pending
                    && matches!(card.zone, Zone::Graveyard | Zone::Exile)
            })
            .map(|card| CommanderZoneDecision {
                owner: *owner,
                object: card.reference(),
            })
    })
}

pub fn complete_commander_zone(
    state: &mut State,
    catalog: &Catalog,
    decision: CommanderZoneDecision,
    move_to_command: bool,
) -> Result<(), CombatError> {
    let order = crate::game::scheduler::apnap_order(state);
    if commander_decision(state, &order) != Some(decision) {
        return Err(invalid_selection("The commander-zone choice has expired"));
    }
    if move_to_command {
        let origin = state.object(decision.object).map_err(state_error)?.zone;
        let destination = state
            .move_object(decision.object, Zone::Command, None)
            .map_err(state_error)?;
        publish_zone_change(state, catalog, decision.object, origin, destination)
            .map_err(event_error)?;
    } else {
        state
            .clear_commander_zone_pending(decision.object)
            .map_err(state_error)?;
    }
    Ok(())
}

fn reconcile_combatants(catalog: &Catalog, state: &mut State) -> Result<bool, CombatError> {
    let mut kept_attackers = BTreeSet::new();
    let mut kept_blockers = BTreeSet::new();
    if let Some(active) = state.combat.attacking_player {
        for attack in state.combat.attacks() {
            if state
                .player(attack.defender)
                .is_ok_and(|player| player.in_game)
                && live_combatant(catalog, state, attack.attacker, active)?
            {
                kept_attackers.insert(attack.attacker);
            }
        }
    }
    for block in &state.combat.blocks {
        if live_combatant(catalog, state, block.assignment.blocker, block.controller)? {
            kept_blockers.insert(block.assignment.blocker);
        }
    }
    let changed = kept_attackers.len() != state.combat.attacks.len()
        || kept_blockers.len() != state.combat.blocks.len();
    if changed {
        state
            .combat
            .attacks
            .retain(|attack| kept_attackers.contains(&attack.assignment.attacker));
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
