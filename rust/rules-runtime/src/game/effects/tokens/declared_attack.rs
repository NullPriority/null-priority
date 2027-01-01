//! Tokens controlled by the attacking seat of a committed direct declaration.

use super::{
    AttackRecipient, CardId, Catalog, Error, StackEntry, State, combat, effect_error, events,
    finalize_created_tokens, require_token, resolve_token_creation_count, scheduler,
};
use crate::game::effects::{EffectProgress, completed, invalid_state};
use crate::game::scheduler::{StackKind, Step};
use crate::game::state::SeatId;

fn original_attack(
    state: &State,
    entry: &StackEntry,
) -> Result<(events::EventId, SeatId, SeatId), Error> {
    let committed = events::occurrences::direct_attack_seats(state, entry.trigger_context)
        .map_err(|error| effect_error(entry, error))?;
    if entry.object.kind != StackKind::TriggeredAbility
        || (!entry.is_copy
            && !entry
                .trigger_occurrence
                .is_some_and(|receipt| receipt.cause == committed.0))
    {
        return Err(invalid_state(
            "declared attacker token is missing its occurrence",
        ));
    }
    Ok(committed)
}

pub(in crate::game::effects) fn actor(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<SeatId>, Error> {
    let (_, attacker, _) = original_attack(state, entry)?;
    Ok(state
        .player(attacker)
        .map_err(invalid_state)?
        .in_game
        .then_some(attacker))
}

pub(in crate::game::effects) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    token: &CardId,
    attacking: bool,
) -> Result<EffectProgress, Error> {
    let (declaration, attacker, defender) = original_attack(state, entry)?;
    if !state.player(attacker).map_err(invalid_state)?.in_game {
        return Ok(completed(false));
    }

    // CR 508.4: an invalid original attack aim leaves the token tapped and
    // nonattacking. It must never choose another defender or a later combat.
    let aim = if attacking
        && state.active_player() == attacker
        && state.player(defender).map_err(invalid_state)?.in_game
        && combat::declaration_id(state) == Some(declaration)
        && matches!(
            scheduler::turn(state).step,
            Step::DeclareAttackers | Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat
        ) {
        combat::beginning_combat_receipt(state)
            .map(|combat| (combat, AttackRecipient::Player(defender)))
    } else {
        None
    };

    let definition = require_token(catalog, token)?;
    let count = resolve_token_creation_count(
        state,
        catalog,
        attacker,
        1,
        definition.card_types.clone(),
        definition.subtypes.clone(),
    )?;
    let mut created = Vec::new();
    for _ in 0..count {
        created.push(
            state
                .create_token(token.clone(), attacker)
                .map_err(|error| effect_error(entry, error))?,
        );
    }
    let created = finalize_created_tokens(
        state, catalog, entry, attacker, created, true, aim, None, false,
    )?;
    Ok(completed(!created.is_empty()))
}
